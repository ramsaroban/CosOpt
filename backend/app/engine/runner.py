"""Analysis orchestration: build context, run rules, de-duplicate, persist, generate remediation."""
from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy.orm import Session

from app.engine.context import AnalysisContext
from app.engine.rules import RULES, RULES_BY_ID
from app.engine.rules.base import CONFIRMED, INSUFFICIENT, POTENTIAL, FindingDraft
from app.engine.savings import apply_savings_counting, dedupe_findings
from app.models import AnalysisRun, Finding, utcnow
from app.remediation.generator import create_remediations


class ThresholdError(ValueError):
    pass


def resolve_thresholds(overrides: dict[str, dict[str, float]] | None) -> dict[str, dict[str, float]]:
    resolved = {rule.meta.rule_id: dict(rule.meta.default_thresholds) for rule in RULES}
    for rule_id, values in (overrides or {}).items():
        if rule_id not in RULES_BY_ID:
            raise ThresholdError(f"Unknown rule '{rule_id}'. Known rules: {', '.join(RULES_BY_ID)}.")
        for key, value in values.items():
            if key not in resolved[rule_id]:
                raise ThresholdError(
                    f"Unknown threshold '{key}' for {rule_id}. Allowed: {', '.join(resolved[rule_id])}."
                )
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
                raise ThresholdError(f"Threshold {rule_id}.{key} must be a non-negative number.")
            resolved[rule_id][key] = float(value)
    return resolved


def evaluate(ctx: AnalysisContext, thresholds: dict[str, dict[str, float]]) -> tuple[list[FindingDraft], int]:
    drafts: list[FindingDraft] = []
    for rule in RULES:
        produced = rule.evaluate(ctx, thresholds[rule.meta.rule_id])
        ctx.flagged[rule.meta.rule_id] = {
            d.resource_id for d in produced if d.classification in (CONFIRMED, POTENTIAL)
        }
        drafts.extend(produced)
    unique, duplicates = dedupe_findings(drafts)
    apply_savings_counting(unique)
    return unique, duplicates


def build_summary(ctx: AnalysisContext, drafts: list[FindingDraft], duplicates: int) -> dict[str, Any]:
    counted = [d for d in drafts if d.savings_counted]
    savings_by_class = {
        CONFIRMED: round(sum(d.estimated_monthly_savings for d in counted if d.classification == CONFIRMED), 2),
        POTENTIAL: round(sum(d.estimated_monthly_savings for d in counted if d.classification == POTENTIAL), 2),
    }
    savings_by_rule: Counter = Counter()
    for d in counted:
        savings_by_rule[d.rule_id] += d.estimated_monthly_savings
    actionable = [d for d in drafts if d.classification in (CONFIRMED, POTENTIAL)]

    data_warnings = []
    if not ctx.has_billing:
        data_warnings.append("No billing data uploaded: costs and billing-based savings cannot be calculated.")
    elif not ctx.has_billing_resource_ids:
        data_warnings.append("Billing data has no resource IDs: findings cannot be matched to billed costs.")
    if not ctx.has_inventory:
        data_warnings.append("No resource inventory uploaded: unattached volumes and instance state cannot be evaluated.")
    if not ctx.has_utilization:
        data_warnings.append("No utilization metrics uploaded: idle and underutilized instances cannot be detected.")
    if len(ctx.currencies) > 1:
        data_warnings.append(f"Billing contains multiple currencies ({', '.join(ctx.currencies)}).")
    if ctx.duplicate_inventory_ids:
        data_warnings.append(
            f"{len(ctx.duplicate_inventory_ids)} resource(s) appear in several inventory uploads; the latest upload was used."
        )

    return {
        "total_spend": ctx.total_spend,
        "latest_period": ctx.latest_period,
        "latest_period_spend": ctx.latest_period_spend,
        "billing_periods": ctx.periods,
        "currency": ctx.currencies[0] if len(ctx.currencies) == 1 else ("MIXED" if ctx.currencies else "USD"),
        "potential_monthly_savings": round(sum(savings_by_class.values()), 2),
        "savings_by_classification": savings_by_class,
        "savings_by_rule": {k: round(v, 2) for k, v in savings_by_rule.items()},
        "findings_total": len(drafts),
        "actionable_findings": len(actionable),
        "high_risk_findings": sum(1 for d in actionable if d.risk_level == "high"),
        "by_classification": dict(Counter(d.classification for d in drafts)),
        "by_risk": dict(Counter(d.risk_level for d in drafts)),
        "by_rule": dict(Counter(d.rule_id for d in drafts)),
        "insufficient_data_findings": sum(1 for d in drafts if d.classification == INSUFFICIENT),
        "duplicate_findings_prevented": duplicates,
        "resources_in_inventory": len(ctx.resources),
        "resources_with_billing": len(ctx.costs),
        "resources_with_utilization": len(ctx.utilization),
        "reference_date": ctx.reference_date.isoformat() if ctx.reference_date else None,
        "data_warnings": data_warnings,
        "llm_used": False,
    }


def run_analysis(db: Session, overrides: dict[str, dict[str, float]] | None = None) -> AnalysisRun:
    thresholds = resolve_thresholds(overrides)
    lookback = 30.0
    ctx = AnalysisContext.from_db(db, utilization_lookback_days=lookback)
    run = AnalysisRun(
        status="running",
        thresholds=thresholds,
        upload_ids=sorted(u.id for u in ctx.uploads),
        is_sample=bool(ctx.uploads) and all(u.is_sample for u in ctx.uploads),
    )
    db.add(run)
    db.flush()
    try:
        drafts, duplicates = evaluate(ctx, thresholds)
        findings = []
        for d in drafts:
            finding = Finding(
                run_id=run.id, rule_id=d.rule_id, rule_name=d.rule_name, category=d.category,
                classification=d.classification, risk_level=d.risk_level, resource_id=d.resource_id,
                resource_type=d.resource_type, region=d.region, account_id=d.account_id, title=d.title,
                description=d.description, monthly_cost=round(d.monthly_cost, 2) if d.monthly_cost is not None else None,
                estimated_monthly_savings=d.estimated_monthly_savings, savings_counted=d.savings_counted,
                savings_calculation=d.savings_calculation, evidence=d.evidence,
                recommended_action=d.recommended_action, action_type=d.action_type, action_params=d.action_params,
                data_completeness=d.data_completeness, confidence=d.confidence, missing_data=d.missing_data,
                warnings=d.warnings,
            )
            db.add(finding)
            findings.append(finding)
        db.flush()
        remediations, skipped = create_remediations(db, run, findings)
        summary = build_summary(ctx, drafts, duplicates)
        summary["remediations_generated"] = len(remediations)
        summary["remediations_skipped"] = skipped
        summary["thresholds_customized"] = bool(overrides)
        run.summary = summary
        run.status = "completed"
    except Exception as exc:  # pragma: no cover - persisted for visibility
        db.rollback()
        run = AnalysisRun(status="failed", thresholds=thresholds, upload_ids=[], summary={}, error=str(exc))
        db.add(run)
    run.completed_at = utcnow()
    db.commit()
    return run
