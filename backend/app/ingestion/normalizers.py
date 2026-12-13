"""Row-level normalization and validation into the common internal data structure."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable

import pandas as pd

from app.aws_reference import (
    ACCOUNT_ID_RE,
    AVAILABILITY_ZONE_RE,
    GLOBAL_REGION_VALUES,
    ID_PATTERN_BY_TYPE,
    LOCATION_TO_REGION,
    RESOURCE_TYPE_EBS,
    RESOURCE_TYPE_EC2,
    canonical_service,
    infer_type_from_id,
    is_valid_region,
)
from app.config import settings
from app.ingestion.columns import describe_aliases, missing_required, normalize_header, resolve_columns


class RowError(ValueError):
    pass


@dataclass
class NormalizationResult:
    dataset_type: str
    records: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    column_mapping: dict[str, str] = field(default_factory=dict)
    total_rows: int = 0
    rejected_rows: int = 0
    fatal: bool = False

    def add_row_error(self, message: str) -> None:
        self.rejected_rows += 1
        if len(self.errors) < settings.max_reported_row_errors:
            self.errors.append(message)
        elif len(self.errors) == settings.max_reported_row_errors:
            self.errors.append("Further row errors omitted.")


# ---------------------------------------------------------------- value parsers

def is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and value.strip() == ""


def as_text(value: Any) -> str | None:
    if is_blank(value):
        return None
    return str(value).strip()


def parse_float(value: Any, field_name: str) -> float | None:
    if is_blank(value):
        return None
    if isinstance(value, bool):
        raise RowError(f"'{field_name}' value {value!r} is not a number")
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        cleaned = str(value).strip().replace(",", "").replace("$", "")
        try:
            number = float(cleaned)
        except ValueError as exc:
            raise RowError(f"'{field_name}' value {value!r} is not a number") from exc
    if math.isnan(number) or math.isinf(number):
        raise RowError(f"'{field_name}' value {value!r} is not a finite number")
    return number


def parse_datetime(value: Any, field_name: str) -> datetime | None:
    if is_blank(value):
        return None
    try:
        ts = pd.to_datetime(str(value).strip(), utc=True)
    except (ValueError, TypeError, OverflowError) as exc:
        raise RowError(f"'{field_name}' value {value!r} is not a recognizable date/time") from exc
    if pd.isna(ts):
        raise RowError(f"'{field_name}' value {value!r} is not a recognizable date/time")
    return ts.tz_convert(None).to_pydatetime()


_PERIOD_RE = re.compile(r"^(\d{4})[-/]?(\d{2})$")


def parse_billing_period(value: Any) -> str | None:
    if is_blank(value):
        return None
    text = str(value).strip().split("/")[0]  # "2026-11-01/2026-12-01" interval form
    match = _PERIOD_RE.match(text)
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        if 1 <= month <= 12:
            return f"{year:04d}-{month:02d}"
        raise RowError(f"'billing_period' value {value!r} has an invalid month")
    dt = parse_datetime(text, "billing_period")
    return f"{dt.year:04d}-{dt.month:02d}" if dt else None


def normalize_region(value: Any) -> tuple[str | None, bool]:
    """Return (region_code or None, recognized). None + recognized=True means global/blank."""
    text = as_text(value)
    if text is None or text.lower() in GLOBAL_REGION_VALUES:
        return None, True
    lower = text.lower()
    if lower in LOCATION_TO_REGION:
        return LOCATION_TO_REGION[lower], True
    az = AVAILABILITY_ZONE_RE.match(lower)
    if az:
        lower = az.group(1)
    return (lower, True) if is_valid_region(lower) else (lower, False)


def extract_resource_id(value: Any) -> str | None:
    """Billing exports often carry ARNs; reduce them to the trailing resource identifier."""
    text = as_text(value)
    if text is None:
        return None
    if text.startswith("arn:"):
        resource_part = text.split(":", 5)[-1]
        return resource_part.rsplit("/", 1)[-1] or text
    return text


_TRUE = {"true", "yes", "y", "1", "attached", "in-use", "in_use", "inuse", "attaching"}
_FALSE = {"false", "no", "n", "0", "detached", "unattached", "available", "none", "not attached", "detaching"}


def parse_attachment(value: Any) -> str | None:
    if isinstance(value, bool):
        return "attached" if value else "unattached"
    text = as_text(value)
    if text is None:
        return None
    lower = text.lower()
    if lower in _TRUE:
        return "attached"
    if lower in _FALSE:
        return "unattached"
    raise RowError(f"'attachment_state' value {value!r} is not recognized (use attached/unattached)")


_EC2_TYPES = {"ec2_instance", "ec2", "instance", "aws_ec2_instance", "ec2instance", "virtual_machine", "vm"}
_EBS_TYPES = {"ebs_volume", "ebs", "volume", "aws_ec2_volume", "ebsvolume", "ebs_volumes"}


def normalize_resource_type(value: Any, resource_id: str) -> tuple[str, str | None]:
    """Return (resource_type, warning)."""
    inferred = infer_type_from_id(resource_id)
    text = as_text(value)
    if text is None:
        if inferred:
            return inferred, None
        raise RowError("missing 'resource_type' and it cannot be inferred from the resource ID")
    key = normalize_header(text)
    if key in _EC2_TYPES:
        declared = RESOURCE_TYPE_EC2
    elif key in _EBS_TYPES:
        declared = RESOURCE_TYPE_EBS
    elif inferred:
        return inferred, f"resource_type {text!r} not recognized; inferred '{inferred}' from ID prefix"
    else:
        return key, None
    if inferred and inferred != declared:
        raise RowError(f"resource_type '{declared}' does not match resource ID {resource_id!r}")
    return declared, None


def parse_tags(value: Any) -> dict[str, str]:
    if is_blank(value):
        return {}
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    if isinstance(value, list):
        return {str(t.get("Key")): str(t.get("Value", "")) for t in value if isinstance(t, dict) and "Key" in t}
    text = str(value).strip()
    if text.startswith("{") or text.startswith("["):
        try:
            return parse_tags(json.loads(text))
        except json.JSONDecodeError as exc:
            raise RowError(f"'tags' value is not valid JSON: {exc.msg}") from exc
    tags = {}
    for part in re.split(r"[;|]", text):
        if not part.strip():
            continue
        if "=" not in part:
            raise RowError(f"'tags' entry {part!r} is not in key=value form")
        key, _, val = part.partition("=")
        tags[key.strip()] = val.strip()
    return tags


def _json_safe(value: Any) -> Any:
    if is_blank(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, dict)):
        return json.loads(json.dumps(value, default=str))
    return str(value)


# ---------------------------------------------------------------- dataset normalizers

def _row_label(file_format: str, index: int) -> str:
    return f"Row {index + 2}" if file_format == "csv" else f"Record {index + 1}"


def _billing_row(raw: dict[str, Any], m: dict[str, str], ctx: dict[str, Any]) -> dict[str, Any]:
    get = lambda f: raw.get(m[f]) if f in m else None  # noqa: E731
    cost = parse_float(get("cost"), "cost")
    if cost is None:
        raise RowError("missing required value 'cost'")
    service = as_text(get("service"))
    if service is None:
        raise RowError("missing required value 'service'")
    usage_dt = parse_datetime(get("usage_date"), "usage_date")
    period = parse_billing_period(get("billing_period")) or (
        f"{usage_dt.year:04d}-{usage_dt.month:02d}" if usage_dt else None
    )
    if period is None:
        raise RowError("missing billing period (provide 'billing_period' or 'usage_date')")
    region, recognized = normalize_region(get("region"))
    if not recognized:
        raise RowError(f"region {region!r} is not a recognized AWS region")
    account = as_text(get("account_id"))
    if account and not ACCOUNT_ID_RE.match(account):
        ctx["bad_accounts"].add(account)
    if cost < 0:
        ctx["negative_rows"] += 1
    currency = (as_text(get("currency")) or "USD").upper()
    return {
        "account_id": account,
        "service": canonical_service(service),
        "region": region,
        "resource_id": extract_resource_id(get("resource_id")),
        "usage_type": as_text(get("usage_type")),
        "usage_quantity": parse_float(get("usage_quantity"), "usage_quantity"),
        "cost": round(cost, 6),
        "currency": currency,
        "billing_period": period,
        "usage_date": usage_dt.date() if usage_dt else None,
    }


def _inventory_row(raw: dict[str, Any], m: dict[str, str], ctx: dict[str, Any]) -> dict[str, Any]:
    get = lambda f: raw.get(m[f]) if f in m else None  # noqa: E731
    resource_id = extract_resource_id(get("resource_id"))
    if resource_id is None:
        raise RowError("missing required value 'resource_id'")
    rtype, warning = normalize_resource_type(get("resource_type"), resource_id)
    if warning:
        ctx["type_warnings"] += 1
    pattern = ID_PATTERN_BY_TYPE.get(rtype)
    if pattern and not pattern.match(resource_id):
        raise RowError(f"resource ID {resource_id!r} is not a valid {rtype} ID")
    region, recognized = normalize_region(get("region"))
    if region is None:
        raise RowError("missing required value 'region'")
    if not recognized:
        raise RowError(f"region {region!r} is not a recognized AWS region")
    state = as_text(get("state"))
    attached_to = extract_resource_id(get("attached_to"))
    attributes = {}
    for original in ctx["unmapped"]:
        value = _json_safe(raw.get(original))
        if value is not None:
            attributes[normalize_header(original)] = value
    return {
        "resource_id": resource_id,
        "resource_type": rtype,
        "region": region,
        "state": state.lower().replace(" ", "-").replace("_", "-") if state else None,
        "created_at": parse_datetime(get("created_at"), "created_at"),
        "attachment_state": parse_attachment(get("attachment_state")),
        "attached_to": attached_to,
        "instance_type": (as_text(get("instance_type")) or "").lower() or None,
        "volume_type": (as_text(get("volume_type")) or "").lower() or None,
        "size_gb": parse_float(get("size_gb"), "size_gb"),
        "name": as_text(get("name")),
        "tags": parse_tags(get("tags")) if "tags" in m else None,
        "attributes": attributes,
    }


def _percent(value: Any, name: str) -> float | None:
    number = parse_float(value, name)
    if number is not None and not 0 <= number <= 100:
        raise RowError(f"'{name}' value {number} is outside 0-100%")
    return number


def _non_negative(value: Any, name: str) -> float | None:
    number = parse_float(value, name)
    if number is not None and number < 0:
        raise RowError(f"'{name}' value {number} must not be negative")
    return number


def _utilization_row(raw: dict[str, Any], m: dict[str, str], ctx: dict[str, Any]) -> dict[str, Any]:
    get = lambda f: raw.get(m[f]) if f in m else None  # noqa: E731
    resource_id = extract_resource_id(get("resource_id"))
    if resource_id is None:
        raise RowError("missing required value 'resource_id'")
    ts = parse_datetime(get("timestamp"), "timestamp")
    if ts is None:
        raise RowError("missing required value 'timestamp'")
    cpu = _percent(get("cpu_avg"), "cpu_avg")
    mem = _percent(get("memory_avg"), "memory_avg")
    if cpu is None and mem is None:
        raise RowError("row has neither 'cpu_avg' nor 'memory_avg' values")
    period = _non_negative(get("period_hours"), "period_hours")
    if period == 0:
        raise RowError("'period_hours' must be greater than zero")
    return {
        "resource_id": resource_id,
        "timestamp": ts,
        "period_hours": period if period is not None else 24.0,
        "cpu_avg": cpu,
        "cpu_max": _percent(get("cpu_max"), "cpu_max"),
        "memory_avg": mem,
        "memory_max": _percent(get("memory_max"), "memory_max"),
        "network_in_bytes": _non_negative(get("network_in_bytes"), "network_in_bytes"),
        "network_out_bytes": _non_negative(get("network_out_bytes"), "network_out_bytes"),
        "disk_read_bytes": _non_negative(get("disk_read_bytes"), "disk_read_bytes"),
        "disk_write_bytes": _non_negative(get("disk_write_bytes"), "disk_write_bytes"),
    }


ROW_NORMALIZERS: dict[str, Callable[[dict, dict, dict], dict]] = {
    "billing": _billing_row,
    "inventory": _inventory_row,
    "utilization": _utilization_row,
}


def _collect_headers(rows: list[dict[str, Any]]) -> list[str]:
    headers: dict[str, None] = {}
    for row in rows:
        for key in row.keys():
            headers.setdefault(str(key), None)
    return list(headers)


def normalize_rows(dataset_type: str, rows: list[dict[str, Any]], file_format: str) -> NormalizationResult:
    result = NormalizationResult(dataset_type=dataset_type, total_rows=len(rows))
    headers = _collect_headers(rows)
    mapping, unmapped = resolve_columns(dataset_type, headers)
    result.column_mapping = mapping

    missing = missing_required(dataset_type, mapping)
    if missing:
        result.fatal = True
        result.rejected_rows = len(rows)
        for field_name in missing:
            result.errors.append(f"Missing required column: {describe_aliases(dataset_type, field_name)}.")
        result.errors.append(f"Columns found in file: {', '.join(headers[:30])}.")
        return result

    ctx: dict[str, Any] = {"unmapped": unmapped, "bad_accounts": set(), "negative_rows": 0, "type_warnings": 0}
    normalizer = ROW_NORMALIZERS[dataset_type]
    seen_keys: set[tuple] = set()
    duplicates = 0
    for index, raw in enumerate(rows):
        try:
            record = normalizer(raw, mapping, ctx)
        except RowError as exc:
            result.add_row_error(f"{_row_label(file_format, index)}: {exc}")
            continue
        if dataset_type == "inventory":
            key = (record["resource_id"],)
        elif dataset_type == "utilization":
            key = (record["resource_id"], record["timestamp"])
        else:
            key = None
        if key is not None:
            if key in seen_keys:
                duplicates += 1
                continue
            seen_keys.add(key)
        result.records.append(record)

    if duplicates:
        result.warnings.append(f"{duplicates} duplicate row(s) were ignored (same resource and timestamp/ID).")
    if dataset_type == "billing":
        if "currency" not in mapping:
            result.warnings.append("No currency column found; costs are assumed to be USD.")
        currencies = {r["currency"] for r in result.records}
        if len(currencies) > 1:
            result.warnings.append(f"Multiple currencies found ({', '.join(sorted(currencies))}); totals mix currencies.")
        if "resource_id" not in mapping:
            result.warnings.append(
                "No resource ID column found; costs can be analysed by service/region but not matched to resources."
            )
        if ctx["bad_accounts"]:
            result.warnings.append(f"{len(ctx['bad_accounts'])} account ID(s) are not 12-digit AWS account IDs.")
        if ctx["negative_rows"]:
            result.warnings.append(f"{ctx['negative_rows']} row(s) have negative cost (credits/refunds) and were kept.")
    if dataset_type == "inventory":
        if "tags" not in mapping:
            result.warnings.append("No tags column found; protection/ownership tags cannot be checked.")
        if ctx["type_warnings"]:
            result.warnings.append(f"{ctx['type_warnings']} row(s) had an unrecognized resource_type inferred from the ID.")
    if dataset_type == "utilization":
        if "period_hours" not in mapping:
            result.warnings.append("No observation period column found; each row is assumed to cover 24 hours.")
        if "memory_avg" not in mapping:
            result.warnings.append("No memory metrics found; rightsizing recommendations will require memory data.")
    if unmapped and dataset_type != "inventory":
        result.warnings.append(f"Ignored unrecognized column(s): {', '.join(unmapped[:15])}.")
    return result
