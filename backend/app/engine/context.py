"""AnalysisContext: a read-only, pre-aggregated view of all uploaded data for the rules."""
from __future__ import annotations

import calendar
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BillingRecord, Resource, Upload, UtilizationMetric


@dataclass
class ResourceCost:
    resource_id: str
    total_cost: float = 0.0
    cost_by_period: dict[str, float] = field(default_factory=dict)
    days_by_period: dict[str, set] = field(default_factory=dict)
    services: set[str] = field(default_factory=set)
    regions: set[str] = field(default_factory=set)
    account_ids: set[str] = field(default_factory=set)
    usage_types: set[str] = field(default_factory=set)
    line_items: int = 0
    # Filled by AnalysisContext
    monthly_cost: float = 0.0
    run_rate_period: str | None = None
    run_rate_method: str = ""

    @property
    def service(self) -> str | None:
        return sorted(self.services)[0] if self.services else None

    @property
    def region(self) -> str | None:
        return sorted(self.regions)[0] if self.regions else None

    @property
    def account_id(self) -> str | None:
        return sorted(self.account_ids)[0] if self.account_ids else None


@dataclass
class UtilizationSummary:
    resource_id: str
    datapoints: int
    observed_days: int
    observed_hours: float
    window_start: datetime
    window_end: datetime
    cpu_avg: float | None
    cpu_peak: float | None
    cpu_peak_source: str | None
    memory_avg: float | None
    memory_peak: float | None
    memory_datapoints: int
    network_mb_per_day: float | None
    disk_mb_per_day: float | None

    @property
    def has_cpu_max(self) -> bool:
        return self.cpu_peak_source is not None and self.cpu_peak_source.startswith("maximum")


def _weighted_mean(pairs: list[tuple[float, float]]) -> float | None:
    total_weight = sum(w for _, w in pairs)
    if not pairs or total_weight <= 0:
        return None
    return sum(v * w for v, w in pairs) / total_weight


def summarize_utilization(metrics: list[UtilizationMetric], lookback_days: float) -> UtilizationSummary | None:
    if not metrics:
        return None
    latest = max(m.timestamp for m in metrics)
    cutoff = latest - timedelta(days=lookback_days)
    window = sorted((m for m in metrics if m.timestamp > cutoff), key=lambda m: m.timestamp)
    cpu_pairs = [(m.cpu_avg, m.period_hours) for m in window if m.cpu_avg is not None]
    mem_pairs = [(m.memory_avg, m.period_hours) for m in window if m.memory_avg is not None]
    cpu_max_values = [m.cpu_max for m in window if m.cpu_max is not None]
    if cpu_max_values:
        cpu_peak, cpu_peak_source = max(cpu_max_values), "maximum of reported cpu_max values"
    elif cpu_pairs:
        cpu_peak, cpu_peak_source = max(v for v, _ in cpu_pairs), "highest per-period cpu_avg (no cpu_max supplied)"
    else:
        cpu_peak, cpu_peak_source = None, None
    mem_max_values = [m.memory_max for m in window if m.memory_max is not None]
    memory_peak = max(mem_max_values) if mem_max_values else (max(v for v, _ in mem_pairs) if mem_pairs else None)

    observed_hours = sum(m.period_hours for m in window)
    observed_days = len({m.timestamp.date() for m in window})
    days_equiv = observed_hours / 24.0 if observed_hours else 0

    def per_day_mb(attrs: tuple[str, str]) -> float | None:
        rows = [m for m in window if any(getattr(m, a) is not None for a in attrs)]
        if not rows or days_equiv <= 0:
            return None
        total = sum(sum(getattr(m, a) or 0.0 for a in attrs) for m in rows)
        hours = sum(m.period_hours for m in rows)
        return total / (1024 * 1024) / (hours / 24.0)

    return UtilizationSummary(
        resource_id=window[0].resource_id,
        datapoints=len(window),
        observed_days=observed_days,
        observed_hours=observed_hours,
        window_start=window[0].timestamp,
        window_end=window[-1].timestamp,
        cpu_avg=_weighted_mean(cpu_pairs),
        cpu_peak=cpu_peak,
        cpu_peak_source=cpu_peak_source,
        memory_avg=_weighted_mean(mem_pairs),
        memory_peak=memory_peak,
        memory_datapoints=len(mem_pairs),
        network_mb_per_day=per_day_mb(("network_in_bytes", "network_out_bytes")),
        disk_mb_per_day=per_day_mb(("disk_read_bytes", "disk_write_bytes")),
    )


class AnalysisContext:
    def __init__(
        self,
        billing: list[BillingRecord],
        resources: list[Resource],
        metrics: list[UtilizationMetric],
        uploads: list[Upload],
        utilization_lookback_days: float = 30,
    ):
        self.billing = billing
        self.uploads = uploads
        self.has_billing = bool(billing)
        self.has_inventory = bool(resources)
        self.has_utilization = bool(metrics)
        self.has_billing_resource_ids = any(b.resource_id for b in billing)

        # Latest upload wins when the same resource appears in several inventory uploads.
        self.resources: dict[str, Resource] = {}
        self.duplicate_inventory_ids: set[str] = set()
        for res in sorted(resources, key=lambda r: (r.upload_id, r.id)):
            if res.resource_id in self.resources:
                self.duplicate_inventory_ids.add(res.resource_id)
            self.resources[res.resource_id] = res

        self.periods = sorted({b.billing_period for b in billing})
        self.latest_period = self.periods[-1] if self.periods else None
        self.total_spend = round(sum(b.cost for b in billing), 2)
        self.latest_period_spend = round(sum(b.cost for b in billing if b.billing_period == self.latest_period), 2)
        self.currencies = sorted({b.currency for b in billing})

        self.costs: dict[str, ResourceCost] = {}
        for b in billing:
            if not b.resource_id:
                continue
            rc = self.costs.setdefault(b.resource_id, ResourceCost(resource_id=b.resource_id))
            rc.total_cost += b.cost
            rc.cost_by_period[b.billing_period] = rc.cost_by_period.get(b.billing_period, 0.0) + b.cost
            if b.usage_date:
                rc.days_by_period.setdefault(b.billing_period, set()).add(b.usage_date)
            rc.services.add(b.service)
            if b.region:
                rc.regions.add(b.region)
            if b.account_id:
                rc.account_ids.add(b.account_id)
            if b.usage_type:
                rc.usage_types.add(b.usage_type)
            rc.line_items += 1
        for rc in self.costs.values():
            self._compute_run_rate(rc)

        by_resource: dict[str, list[UtilizationMetric]] = defaultdict(list)
        for m in metrics:
            by_resource[m.resource_id].append(m)
        self.utilization: dict[str, UtilizationSummary] = {}
        for rid, rows in by_resource.items():
            summary = summarize_utilization(rows, utilization_lookback_days)
            if summary:
                self.utilization[rid] = summary

        positive = [rc.monthly_cost for rc in self.costs.values() if rc.monthly_cost > 0]
        self.median_resource_monthly_cost = statistics.median(positive) if positive else 0.0
        self.reference_date = self._reference_date(metrics)
        # rule_id -> resource IDs flagged (confirmed/potential) by rules that already ran in this analysis.
        self.flagged: dict[str, set[str]] = {}

    def _reference_date(self, metrics: list[UtilizationMetric]) -> datetime | None:
        """'As of' date derived from the data itself (never the wall clock) for reproducibility."""
        candidates: list[datetime] = []
        if self.latest_period:
            year, month = map(int, self.latest_period.split("-"))
            candidates.append(datetime(year, month, calendar.monthrange(year, month)[1]))
        if metrics:
            candidates.append(max(m.timestamp for m in metrics))
        created = [r.created_at for r in self.resources.values() if r.created_at]
        if created:
            candidates.append(max(created))
        return max(candidates) if candidates else None

    def _compute_run_rate(self, rc: ResourceCost) -> None:
        """Monthly run-rate = cost in the dataset's latest billing period.

        If that period is covered by daily line items for fewer days than the month has,
        the cost is extrapolated linearly to a full month.
        """
        period = self.latest_period
        rc.run_rate_period = period
        if period is None or period not in rc.cost_by_period:
            rc.monthly_cost = 0.0
            rc.run_rate_method = f"No charges for this resource in the latest billing period ({period})."
            return
        cost = rc.cost_by_period[period]
        days = rc.days_by_period.get(period)
        year, month = map(int, period.split("-"))
        days_in_month = calendar.monthrange(year, month)[1]
        if days and len(days) < days_in_month:
            rc.monthly_cost = round(cost / len(days) * days_in_month, 4)
            rc.run_rate_method = (
                f"Cost in {period} covers {len(days)} of {days_in_month} days; "
                f"extrapolated: {cost:.2f} / {len(days)} x {days_in_month}."
            )
        else:
            rc.monthly_cost = round(cost, 4)
            rc.run_rate_method = f"Total billed cost for this resource in {period}."

    def cost_for(self, resource_id: str) -> ResourceCost | None:
        return self.costs.get(resource_id)

    @classmethod
    def from_db(cls, db: Session, utilization_lookback_days: float = 30) -> "AnalysisContext":
        uploads = list(db.scalars(select(Upload).where(Upload.status != "failed")))
        return cls(
            billing=list(db.scalars(select(BillingRecord))),
            resources=list(db.scalars(select(Resource))),
            metrics=list(db.scalars(select(UtilizationMetric))),
            uploads=uploads,
            utilization_lookback_days=utilization_lookback_days,
        )
