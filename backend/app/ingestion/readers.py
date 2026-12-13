"""File readers: turn uploaded CSV/JSON bytes into a list of flat row dictionaries.

Supported JSON layouts (detected deterministically by top-level keys):
  * flat list of objects, or {"records"|"data"|"items"|"rows": [...]}
  * `aws ec2 describe-instances` output   ({"Reservations": [...]})
  * `aws ec2 describe-volumes` output     ({"Volumes": [...]})
  * `aws ce get-cost-and-usage` output    ({"ResultsByTime": [...]}, grouped by one dimension)
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.aws_reference import AVAILABILITY_ZONE_RE


class IngestionError(ValueError):
    """The file as a whole cannot be processed."""


@dataclass
class ReadResult:
    rows: list[dict[str, Any]]
    file_format: str
    layout: str


def detect_format(filename: str, content: bytes) -> str:
    lower = filename.lower()
    if lower.endswith(".csv"):
        return "csv"
    if lower.endswith(".json"):
        return "json"
    head = content.lstrip()[:1]
    if head in (b"[", b"{"):
        return "json"
    raise IngestionError("Unsupported file type. Upload a .csv or .json file.")


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise IngestionError("File encoding is not supported. Use UTF-8.")


def read_csv(content: bytes) -> ReadResult:
    text = _decode(content)
    if not text.strip():
        raise IngestionError("The file is empty.")
    try:
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, skipinitialspace=True)
    except pd.errors.EmptyDataError as exc:
        raise IngestionError("The file is empty.") from exc
    except pd.errors.ParserError as exc:
        raise IngestionError(f"CSV could not be parsed: {exc}") from exc
    frame.columns = [str(c).strip() for c in frame.columns]
    if frame.empty:
        raise IngestionError("The CSV has a header row but no data rows.")
    return ReadResult(rows=frame.to_dict(orient="records"), file_format="csv", layout="csv")


def _tags_to_dict(tags: Any) -> dict[str, str]:
    if not tags:
        return {}
    return {str(t.get("Key")): str(t.get("Value", "")) for t in tags if isinstance(t, dict) and "Key" in t}


def _az_to_region(az: str | None) -> str:
    if not az:
        return ""
    match = AVAILABILITY_ZONE_RE.match(az)
    return match.group(1) if match else az


def _describe_volumes(payload: dict) -> list[dict[str, Any]]:
    rows = []
    for vol in payload.get("Volumes") or []:
        attachments = vol.get("Attachments") or []
        active = [a for a in attachments if a.get("State") in ("attached", "attaching")]
        row: dict[str, Any] = {
            "resource_id": vol.get("VolumeId", ""),
            "resource_type": "ebs_volume",
            "region": _az_to_region(vol.get("AvailabilityZone")),
            "state": vol.get("State", ""),
            "created_at": vol.get("CreateTime", ""),
            "attachment_state": "attached" if active else "unattached",
            "attached_to": active[0].get("InstanceId", "") if active else "",
            "volume_type": vol.get("VolumeType", ""),
            "size_gb": vol.get("Size", ""),
            "source_snapshot_id": vol.get("SnapshotId", ""),
            "encrypted": vol.get("Encrypted", ""),
        }
        if "Tags" in vol:
            tags = _tags_to_dict(vol.get("Tags"))
            row["tags"] = tags
            row["name"] = tags.get("Name", "")
        if active and "DeleteOnTermination" in active[0]:
            row["delete_on_termination"] = active[0]["DeleteOnTermination"]
        rows.append(row)
    return rows


def _describe_instances(payload: dict) -> list[dict[str, Any]]:
    rows = []
    for reservation in payload.get("Reservations") or []:
        for inst in reservation.get("Instances") or []:
            row: dict[str, Any] = {
                "resource_id": inst.get("InstanceId", ""),
                "resource_type": "ec2_instance",
                "region": _az_to_region((inst.get("Placement") or {}).get("AvailabilityZone")),
                "state": (inst.get("State") or {}).get("Name", ""),
                "created_at": inst.get("LaunchTime", ""),
                "instance_type": inst.get("InstanceType", ""),
                "platform": inst.get("PlatformDetails", inst.get("Platform", "")),
                "attached_volumes": ",".join(
                    (m.get("Ebs") or {}).get("VolumeId", "") for m in inst.get("BlockDeviceMappings") or []
                ),
            }
            if "Tags" in inst:
                tags = _tags_to_dict(inst.get("Tags"))
                row["tags"] = tags
                row["name"] = tags.get("Name", "")
            rows.append(row)
    return rows


def _cost_explorer(payload: dict) -> list[dict[str, Any]]:
    rows = []
    for period in payload.get("ResultsByTime") or []:
        start = (period.get("TimePeriod") or {}).get("Start", "")
        for group in period.get("Groups") or []:
            metrics = group.get("Metrics") or {}
            metric = metrics.get("UnblendedCost") or metrics.get("BlendedCost") or next(iter(metrics.values()), {})
            keys = group.get("Keys") or [""]
            rows.append(
                {
                    "service": keys[0],
                    "cost": metric.get("Amount", ""),
                    "currency": metric.get("Unit", "USD"),
                    "billing_period": start,
                }
            )
    return rows


def read_json(content: bytes) -> ReadResult:
    text = _decode(content)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise IngestionError(f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc

    layout = "json_records"
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        if "Reservations" in payload:
            rows, layout = _describe_instances(payload), "aws_describe_instances"
        elif "Volumes" in payload:
            rows, layout = _describe_volumes(payload), "aws_describe_volumes"
        elif "ResultsByTime" in payload:
            rows, layout = _cost_explorer(payload), "aws_cost_explorer"
        else:
            key = next((k for k in ("records", "data", "items", "rows") if isinstance(payload.get(k), list)), None)
            if key is None:
                raise IngestionError(
                    "Unsupported JSON layout. Provide a list of records, an object with a 'records' list, "
                    "or raw output of 'aws ec2 describe-instances', 'aws ec2 describe-volumes' or "
                    "'aws ce get-cost-and-usage'."
                )
            rows = payload[key]
    else:
        raise IngestionError("Unsupported JSON layout: expected an array or object at the top level.")

    if not rows:
        raise IngestionError("The JSON file contains no records.")
    if not all(isinstance(r, dict) for r in rows):
        raise IngestionError("Every JSON record must be an object.")
    return ReadResult(rows=rows, file_format="json", layout=layout)


def read_file(filename: str, content: bytes) -> ReadResult:
    if not content:
        raise IngestionError("The file is empty.")
    fmt = detect_format(filename, content)
    return read_csv(content) if fmt == "csv" else read_json(content)
