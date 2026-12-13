"""Duplicate-finding prevention and savings de-overlap."""
from __future__ import annotations

from collections import defaultdict

from app.engine.rules.base import CONFIRMED, POTENTIAL, FindingDraft

_CLASS_PRIORITY = {CONFIRMED: 0, POTENTIAL: 1}


def dedupe_findings(drafts: list[FindingDraft]) -> tuple[list[FindingDraft], int]:
    """At most one finding per (rule, resource). Returns (unique findings, number dropped)."""
    seen: set[tuple[str, str]] = set()
    unique = []
    for d in drafts:
        key = (d.rule_id, d.resource_id)
        if key in seen:
            continue
        seen.add(key)
        unique.append(d)
    return unique, len(drafts) - len(unique)


def apply_savings_counting(drafts: list[FindingDraft]) -> None:
    """Each resource contributes savings to totals at most once.

    Eligible findings are confirmed/potential with a positive estimate and no exclusion.
    When several findings target the same resource, the confirmed one wins, then the larger estimate.
    """
    by_resource: dict[str, list[FindingDraft]] = defaultdict(list)
    for d in drafts:
        d.savings_counted = False
        eligible = (
            d.classification in _CLASS_PRIORITY
            and d.estimated_monthly_savings is not None
            and d.estimated_monthly_savings > 0
            and "excluded_reason" not in d.savings_calculation
        )
        if eligible:
            by_resource[d.resource_id].append(d)
    for items in by_resource.values():
        items.sort(key=lambda d: (_CLASS_PRIORITY[d.classification], -d.estimated_monthly_savings, d.rule_id))
        winner = items[0]
        winner.savings_counted = True
        for other in items[1:]:
            other.warnings.append(
                f"Savings not counted in totals: overlaps with {winner.rule_id} on the same resource."
            )
