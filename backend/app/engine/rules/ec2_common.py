from __future__ import annotations

import re

from app.aws_reference import EC2_ON_DEMAND, HOURS_PER_MONTH, PRICING_REFERENCE
from app.engine.context import ResourceCost, UtilizationSummary
from app.engine.rules.base import billed_non_positive, evidence, money
from app.models import Resource

PROD_VALUES = {"prod", "production", "prd", "live"}
ENV_TAG_KEYS = {"environment", "env", "stage", "tier"}


def is_production(res: Resource) -> bool:
    for key, value in (res.tags or {}).items():
        if key.lower() in ENV_TAG_KEYS and value.strip().lower() in PROD_VALUES:
            return True
    return bool(res.name and re.search(r"(^|[-_. ])prod(uction)?($|[-_. ])", res.name.lower()))


def utilization_evidence(util: UtilizationSummary) -> list[dict]:
    items = [
        evidence("Observation window",
                 f"{util.window_start:%Y-%m-%d} to {util.window_end:%Y-%m-%d} "
                 f"({util.observed_days} days, {util.datapoints} datapoints)", "utilization.timestamp"),
        evidence("Average CPU (%)", round(util.cpu_avg, 2) if util.cpu_avg is not None else "not provided",
                 "utilization.cpu_avg (period-weighted mean)"),
        evidence("Peak CPU (%)", round(util.cpu_peak, 2) if util.cpu_peak is not None else "not provided",
                 util.cpu_peak_source or "utilization"),
        evidence("Average memory (%)", round(util.memory_avg, 2) if util.memory_avg is not None else "not provided",
                 "utilization.memory_avg"),
    ]
    if util.memory_peak is not None:
        items.append(evidence("Peak memory (%)", round(util.memory_peak, 2), "utilization.memory_max / memory_avg"))
    if util.network_mb_per_day is not None:
        items.append(evidence("Network (MB/day)", round(util.network_mb_per_day, 2), "utilization.network_in/out"))
    if util.disk_mb_per_day is not None:
        items.append(evidence("Disk I/O (MB/day)", round(util.disk_mb_per_day, 2), "utilization.disk_read/write"))
    return items


def compute_cost(res: Resource, rc: ResourceCost | None) -> tuple[float | None, str, str]:
    """Return (monthly compute cost, method, source description)."""
    blocked = billed_non_positive(rc)
    if blocked:
        return None, blocked["method"], blocked["source"]
    if rc and rc.monthly_cost > 0:
        return rc.monthly_cost, "billing_run_rate", f"billing export ({rc.line_items} line items); {rc.run_rate_method}"
    price = EC2_ON_DEMAND.get(res.instance_type or "")
    if price:
        return round(price[0] * HOURS_PER_MONTH, 2), "reference_price_estimate", (
            f"{res.instance_type} at ${price[0]}/hour x {HOURS_PER_MONTH:g} hours; {PRICING_REFERENCE}"
        )
    return None, "not_estimable", "no matching billing records and instance type not in reference price table"


def instance_header_evidence(res: Resource, rc: ResourceCost | None) -> list[dict]:
    return [
        evidence("Instance state", res.state or "not provided", "inventory.state"),
        evidence("Instance type", res.instance_type or "not provided", "inventory.instance_type"),
        evidence("Monthly cost (latest period)", money(rc.monthly_cost if rc else None),
                 f"billing ({rc.line_items} line items)" if rc else "no matching billing records"),
    ]


def sufficiency_problem(util: UtilizationSummary | None, min_days: float, need: str = "cpu") -> str | None:
    if util is None:
        return "No utilization metrics were uploaded for this instance."
    if need == "cpu" and util.cpu_avg is None:
        return "Utilization data contains no CPU metrics for this instance."
    if util.observed_days < min_days:
        return (f"Only {util.observed_days} day(s) of utilization data; at least {min_days:g} days are required "
                "for a reliable conclusion.")
    return None
