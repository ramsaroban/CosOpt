from __future__ import annotations

from app.aws_reference import infer_type_from_id
from app.engine.context import AnalysisContext
from app.engine.rules.base import INFORMATIONAL, FindingDraft, Rule, RuleMeta, completeness, evidence, money


class HighCostResourceRule(Rule):
    meta = RuleMeta(
        rule_id="COST-HIGH-001",
        name="High-cost resource",
        description="Resources whose monthly cost is unusually high relative to the rest of the estate. "
                    "Informational: a high cost is not by itself waste.",
        category="cost_visibility",
        required_inputs=["billing.resource_id", "billing.cost", "billing.billing_period"],
        optional_inputs=["inventory record for resource type/name"],
        default_thresholds={"min_monthly_cost": 250.0, "median_multiplier": 3.0, "min_resources_for_median": 3},
        threshold_descriptions={
            "min_monthly_cost": "Absolute monthly cost a resource must reach to be flagged.",
            "median_multiplier": "Monthly cost must be at least this multiple of the median resource cost.",
            "min_resources_for_median": "Below this number of billed resources only the absolute threshold applies.",
        },
        default_risk_level="low",
        detection_logic=[
            "Monthly run-rate per resource is its billed cost in the latest billing period.",
            "Flagged when run-rate >= min_monthly_cost AND run-rate >= median_multiplier x median run-rate "
            "of all billed resources (median only applied with >= min_resources_for_median resources).",
            "Classified as informational. No savings are claimed and no remediation is generated.",
        ],
        savings_method="None. High cost is surfaced for review; it is not counted as waste.",
    )

    def evaluate(self, ctx: AnalysisContext, t: dict[str, float]) -> list[FindingDraft]:
        billed = [rc for rc in ctx.costs.values() if rc.monthly_cost > 0]
        if not billed:
            return []
        use_median = len(billed) >= t["min_resources_for_median"]
        median = ctx.median_resource_monthly_cost
        threshold = max(t["min_monthly_cost"], t["median_multiplier"] * median if use_median else 0)
        ranked = sorted(billed, key=lambda rc: rc.monthly_cost, reverse=True)
        findings = []
        for rank, rc in enumerate(ranked, start=1):
            if rc.monthly_cost < threshold:
                break
            res = ctx.resources.get(rc.resource_id)
            share = rc.monthly_cost / ctx.latest_period_spend * 100 if ctx.latest_period_spend > 0 else None
            rtype = res.resource_type if res else (infer_type_from_id(rc.resource_id) or "unknown")
            trend = ", ".join(f"{p}: {money(c)}" for p, c in sorted(rc.cost_by_period.items()))
            score, missing = completeness({"billing_cost": True, "inventory_record": res is not None,
                                           "region": rc.region is not None})
            findings.append(self.draft(
                resource_id=rc.resource_id, resource_type=rtype, region=rc.region or (res.region if res else None),
                account_id=rc.account_id, classification=INFORMATIONAL, risk_level="low",
                title=f"High-cost resource {rc.resource_id}",
                description=f"{rc.resource_id} ({rc.service}) costs {money(rc.monthly_cost)}/month"
                            + (f", {share:.1f}% of spend in {ctx.latest_period}" if share is not None else "")
                            + ". This is not classified as waste.",
                recommended_action="Review whether this spend is expected. Consider commitments (Reserved Instances "
                                   "/ Savings Plans), architecture changes or rightsizing if utilization supports it.",
                evidence=[
                    evidence("Monthly cost (latest period)", money(rc.monthly_cost), rc.run_rate_method),
                    evidence("Rank by monthly cost", f"#{rank} of {len(billed)} billed resources", "billing"),
                    evidence("Share of latest-period spend", f"{share:.1f}%" if share is not None else "n/a", "billing"),
                    evidence("Median resource monthly cost", money(median), "billing"),
                    evidence("Flag threshold", money(threshold),
                             f"max(min_monthly_cost, {t['median_multiplier']:g} x median)" if use_median
                             else "min_monthly_cost (too few resources for median)"),
                    evidence("Cost by period", trend, "billing.billing_period"),
                    evidence("Service / usage types", f"{rc.service}; {', '.join(sorted(rc.usage_types)) or 'n/a'}",
                             "billing"),
                ],
                data_completeness=score, missing_data=missing,
                monthly_cost=rc.monthly_cost, estimated_monthly_savings=None,
                savings_calculation={"method": "none", "formula": None, "inputs": {},
                                     "source": "billing export",
                                     "assumptions": ["High cost alone does not indicate waste; no savings are claimed."]},
            ))
        return findings
