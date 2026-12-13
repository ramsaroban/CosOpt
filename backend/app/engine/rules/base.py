"""Rule framework: metadata, finding drafts, and shared helpers.

Every rule is a pure function of (AnalysisContext, thresholds) -> findings, so a run
is fully reproducible from its inputs and recorded thresholds.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.engine.context import AnalysisContext

CONFIRMED = "confirmed"
POTENTIAL = "potential"
INSUFFICIENT = "insufficient_data"
INFORMATIONAL = "informational"

PROTECTION_TAG_KEYS = {"donotdelete", "do-not-delete", "do_not_delete", "protected", "cosopt:protect", "retain"}
PROTECTION_ATTRIBUTE_KEYS = ("deletion_protection", "delete_protection", "termination_protection", "protected")
SNAPSHOT_ATTRIBUTE_KEYS = ("last_snapshot_date", "snapshot_count", "has_recent_snapshot", "latest_snapshot_id")
TRUTHY = {"true", "yes", "y", "1", "enabled", "on"}


@dataclass(frozen=True)
class RuleMeta:
    rule_id: str
    name: str
    description: str
    category: str
    required_inputs: list[str]
    optional_inputs: list[str]
    default_thresholds: dict[str, float]
    threshold_descriptions: dict[str, str]
    default_risk_level: str
    detection_logic: list[str]
    savings_method: str


@dataclass
class FindingDraft:
    rule_id: str
    rule_name: str
    category: str
    classification: str
    risk_level: str
    resource_id: str
    resource_type: str
    region: str | None
    account_id: str | None
    title: str
    description: str
    recommended_action: str
    evidence: list[dict[str, Any]]
    data_completeness: float
    missing_data: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    monthly_cost: float | None = None
    estimated_monthly_savings: float | None = None
    savings_calculation: dict[str, Any] = field(default_factory=dict)
    action_type: str | None = None
    action_params: dict[str, Any] = field(default_factory=dict)
    savings_counted: bool = False

    @property
    def confidence(self) -> str:
        if self.classification == INSUFFICIENT:
            return "low"
        if self.data_completeness >= 0.8:
            return "high" if self.classification in (CONFIRMED, INFORMATIONAL) else "medium"
        if self.data_completeness >= 0.5:
            return "medium"
        return "low"


def evidence(label: str, value: Any, source: str) -> dict[str, Any]:
    if isinstance(value, float):
        value = round(value, 4)
    return {"label": label, "value": value, "source": source}


def completeness(checks: dict[str, bool]) -> tuple[float, list[str]]:
    """Fraction of relevant data points that are present, plus the names of missing ones."""
    if not checks:
        return 1.0, []
    present = sum(1 for ok in checks.values() if ok)
    return round(present / len(checks), 2), [name for name, ok in checks.items() if not ok]


def is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in TRUTHY


def money(value: float | None) -> str:
    return "n/a" if value is None else f"${value:,.2f}"


def billed_non_positive(rc) -> dict[str, Any] | None:
    """Billing matched this resource, but the latest period is zero or a net credit.

    A reference list price must not be substituted: that would invent a charge the
    uploaded bill does not show.
    """
    if rc is None or not rc.line_items or rc.monthly_cost > 0:
        return None
    amount = round(rc.monthly_cost, 2)
    return {
        "method": "billed_non_positive",
        "formula": None,
        "inputs": {"latest_period": rc.run_rate_period, "monthly_cost": amount, "line_items": rc.line_items},
        "source": (
            f"billing export ({rc.line_items} line items for {rc.resource_id}); "
            f"latest-period cost is {amount:.2f}. A reference list price was not substituted."
        ),
        "assumptions": [
            "The uploaded bill shows no positive charge for this resource in the latest period.",
            "Substituting a list price would invent savings the billing export does not support.",
        ],
    }


class Rule(ABC):
    meta: RuleMeta

    @abstractmethod
    def evaluate(self, ctx: AnalysisContext, thresholds: dict[str, float]) -> list[FindingDraft]:
        ...

    def draft(self, **kwargs: Any) -> FindingDraft:
        return FindingDraft(rule_id=self.meta.rule_id, rule_name=self.meta.name, category=self.meta.category, **kwargs)
