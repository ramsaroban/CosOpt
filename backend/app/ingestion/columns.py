"""Column aliasing: maps the many header spellings used by AWS exports to canonical fields."""
from __future__ import annotations

import re

DATASET_TYPES = ("billing", "inventory", "utilization")


def normalize_header(header: str) -> str:
    """'lineItem/UnblendedCost' -> 'line_item_unblended_cost', 'Resource ID' -> 'resource_id'."""
    text = str(header).strip()
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    text = re.sub(r"[^0-9a-zA-Z]+", "_", text).strip("_").lower()
    return text


# Canonical field -> accepted aliases (already normalized), in priority order.
BILLING_ALIASES: dict[str, list[str]] = {
    "account_id": ["account_id", "accountid", "line_item_usage_account_id", "usage_account_id",
                   "linked_account_id", "linked_account", "aws_account_id"],
    "service": ["service", "service_name", "product_name", "product_product_name", "line_item_product_code",
                "product_code", "product_servicecode", "product_service_code"],
    "region": ["region", "region_code", "product_region", "product_region_code", "aws_region",
               "product_location", "location"],
    "resource_id": ["resource_id", "resourceid", "line_item_resource_id", "resource_arn", "resource", "arn"],
    "usage_type": ["usage_type", "usagetype", "line_item_usage_type"],
    "usage_quantity": ["usage_quantity", "usage_amount", "line_item_usage_amount", "quantity", "usage"],
    "cost": ["cost", "unblended_cost", "line_item_unblended_cost", "line_item_net_unblended_cost",
             "blended_cost", "line_item_blended_cost", "amount", "cost_usd", "total_cost"],
    "currency": ["currency", "currency_code", "line_item_currency_code"],
    "billing_period": ["billing_period", "bill_billing_period_start_date", "billing_period_start_date",
                       "invoice_month", "period", "month"],
    "usage_date": ["usage_date", "line_item_usage_start_date", "usage_start_date", "date", "start_date",
                   "time_period_start"],
}

INVENTORY_ALIASES: dict[str, list[str]] = {
    "resource_id": ["resource_id", "resourceid", "instance_id", "volume_id", "id", "arn"],
    "resource_type": ["resource_type", "resourcetype", "type", "kind", "service_type"],
    "region": ["region", "aws_region", "region_code", "availability_zone", "az",
               "placement_availability_zone"],
    "state": ["state", "status", "instance_state", "volume_state", "state_name"],
    "created_at": ["created_at", "creation_date", "create_time", "launch_time", "created", "launch_date"],
    "attachment_state": ["attachment_state", "attachment_status", "attached", "attachment"],
    "attached_to": ["attached_to", "attached_instance_id", "attached_instance", "attachment_instance_id"],
    "instance_type": ["instance_type", "instancetype"],
    "volume_type": ["volume_type", "volumetype", "storage_type"],
    "size_gb": ["size_gb", "size_gib", "volume_size_gb", "volume_size", "size"],
    "name": ["name", "resource_name", "tag_name"],
    "tags": ["tags"],
}

UTILIZATION_ALIASES: dict[str, list[str]] = {
    "resource_id": ["resource_id", "resourceid", "instance_id", "id"],
    "timestamp": ["timestamp", "metric_timestamp", "datetime", "time", "date", "period_start",
                  "observation_date"],
    "period_hours": ["period_hours", "observation_period_hours", "granularity_hours", "period"],
    "cpu_avg": ["cpu_avg", "cpu_utilization_avg", "cpu_utilization", "cpuutilization", "avg_cpu",
                "cpu_average", "average_cpu_utilization", "cpu"],
    "cpu_max": ["cpu_max", "cpu_utilization_max", "max_cpu", "cpu_maximum", "peak_cpu"],
    "memory_avg": ["memory_avg", "memory_utilization", "mem_used_percent", "memory_used_percent",
                   "mem_avg", "avg_memory", "memory"],
    "memory_max": ["memory_max", "max_memory", "mem_max", "memory_maximum", "peak_memory"],
    "network_in_bytes": ["network_in_bytes", "network_in", "networkin"],
    "network_out_bytes": ["network_out_bytes", "network_out", "networkout"],
    "disk_read_bytes": ["disk_read_bytes", "disk_read", "ebs_read_bytes"],
    "disk_write_bytes": ["disk_write_bytes", "disk_write", "ebs_write_bytes"],
}

ALIASES_BY_DATASET = {
    "billing": BILLING_ALIASES,
    "inventory": INVENTORY_ALIASES,
    "utilization": UTILIZATION_ALIASES,
}

# Each inner tuple is "one of these must be present".
REQUIRED_BY_DATASET: dict[str, list[tuple[str, ...]]] = {
    "billing": [("cost",), ("service",), ("billing_period", "usage_date")],
    "inventory": [("resource_id",), ("region",)],
    "utilization": [("resource_id",), ("timestamp",), ("cpu_avg", "memory_avg")],
}


def resolve_columns(dataset_type: str, headers: list[str]) -> tuple[dict[str, str], list[str]]:
    """Return ({canonical: original_header}, [unmapped original headers])."""
    aliases = ALIASES_BY_DATASET[dataset_type]
    normalized = {}
    for h in headers:
        normalized.setdefault(normalize_header(h), h)
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for canonical, candidates in aliases.items():
        for alias in candidates:
            if alias in normalized and alias not in used:
                mapping[canonical] = normalized[alias]
                used.add(alias)
                break
    mapped_originals = set(mapping.values())
    unmapped = [h for h in headers if h not in mapped_originals]
    return mapping, unmapped


def missing_required(dataset_type: str, mapping: dict[str, str]) -> list[str]:
    missing = []
    for group in REQUIRED_BY_DATASET[dataset_type]:
        if not any(field in mapping for field in group):
            missing.append(" or ".join(group))
    return missing


def describe_aliases(dataset_type: str, field: str) -> str:
    fields = field.split(" or ")
    parts = []
    for f in fields:
        aliases = ALIASES_BY_DATASET[dataset_type].get(f, [])
        parts.append(f"'{f}' (accepted headers: {', '.join(aliases[:6])})")
    return " or ".join(parts)
