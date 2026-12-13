from __future__ import annotations

from app.aws_reference import RESOURCE_TYPE_EC2
from app.engine.context import AnalysisContext
from app.engine.rules.base import (
    CONFIRMED,
    INSUFFICIENT,
    POTENTIAL,
    FindingDraft,
    Rule,
    RuleMeta,
    completeness,
    evidence,
    money,
)
from app.engine.rules.ec2_common import (
    compute_cost,
    instance_header_evidence,
    is_production,
    sufficiency_problem,
    utilization_evidence,
)
from app.models import Resource

STOP_WARNING = (
    "Stopping an instance interrupts any workload running on it. Instance-store data is lost, and the public "
    "IPv4 address changes unless an Elastic IP is attached."
)


def is_idle(util, thresholds: dict[str, float]) -> bool:
    return (
        util is not None
        and util.cpu_avg is not None
        and util.cpu_avg < thresholds["cpu_avg_threshold"]
        and (util.cpu_peak is None or util.cpu_peak < thresholds["cpu_peak_threshold"])
    )


class IdleEC2Rule(Rule):
    meta = RuleMeta(
        rule_id="EC2-IDLE-001",
        name="Idle EC2 instance",
        description="Running EC2 instances with consistently low CPU utilization over the observation period.",
        category="idle_compute",
        required_inputs=["inventory.resource_id", "inventory.region", "inventory.state = running",
                         "utilization.cpu_avg over >= min_observation_days"],
        optional_inputs=["billing.cost (by resource_id)", "utilization.cpu_max", "utilization.network_in/out",
                         "inventory.instance_type", "inventory.tags"],
        default_thresholds={
            "cpu_avg_threshold": 5.0,
            "cpu_peak_threshold": 15.0,
            "min_observation_days": 7.0,
            "network_mb_per_day_threshold": 500.0,
        },
        threshold_descriptions={
            "cpu_avg_threshold": "Average CPU % below which an instance is considered idle.",
            "cpu_peak_threshold": "Peak CPU % must also stay below this value (consistently low).",
            "min_observation_days": "Minimum distinct days of utilization data required.",
            "network_mb_per_day_threshold": "If network traffic exceeds this, the finding is downgraded to potential.",
        },
        default_risk_level="medium",
        detection_logic=[
            "Only instances whose inventory state is 'running' are evaluated.",
            "Requires CPU metrics covering at least min_observation_days distinct days in the last 30 days.",
            "Idle when period-weighted average CPU < cpu_avg_threshold AND peak CPU < cpu_peak_threshold.",
            "If network traffic is above network_mb_per_day_threshold the instance may be network-bound; "
            "the finding becomes 'potential'.",
            "Instances tagged or named as production are raised to high risk.",
        ],
        savings_method="Billed compute cost for the instance in the latest billing period (stopping removes "
                       "On-Demand compute charges); reference price x 730 h when unbilled.",
    )

    def evaluate(self, ctx: AnalysisContext, thresholds: dict[str, float]) -> list[FindingDraft]:
        findings = []
        for res in ctx.resources.values():
            if res.resource_type != RESOURCE_TYPE_EC2:
                continue
            finding = self._evaluate(ctx, res, thresholds)
            if finding:
                findings.append(finding)
        return findings

    def _evaluate(self, ctx: AnalysisContext, res: Resource, t: dict[str, float]) -> FindingDraft | None:
        rc = ctx.cost_for(res.resource_id)
        util = ctx.utilization.get(res.resource_id)
        common = dict(resource_id=res.resource_id, resource_type=RESOURCE_TYPE_EC2, region=res.region,
                      account_id=rc.account_id if rc else None)
        if res.state is None:
            return self.draft(
                **common, classification=INSUFFICIENT, risk_level="low",
                title=f"Instance state unknown for {res.resource_id}",
                description="The inventory does not include the instance state, so idle detection cannot run.",
                recommended_action="Provide the instance state (e.g. from 'aws ec2 describe-instances') and re-run.",
                evidence=instance_header_evidence(res, rc), data_completeness=0.25, missing_data=["state"],
                monthly_cost=rc.monthly_cost if rc else None,
            )
        if res.state != "running":
            return None

        problem = sufficiency_problem(util, t["min_observation_days"])
        if problem:
            ev = instance_header_evidence(res, rc)
            if util:
                ev += utilization_evidence(util)
            return self.draft(
                **common, classification=INSUFFICIENT, risk_level="low",
                title=f"Insufficient utilization data for {res.resource_id}",
                description=f"{problem} Billing data alone cannot establish whether an instance is idle.",
                recommended_action=f"Upload CloudWatch CPU metrics covering at least {t['min_observation_days']:g} "
                                   "days for this instance and re-run the analysis.",
                evidence=ev, data_completeness=0.5 if util else 0.25,
                missing_data=["sufficient utilization history"], monthly_cost=rc.monthly_cost if rc else None,
            )
        if not is_idle(util, t):
            return None

        monthly, method, source = compute_cost(res, rc)
        classification = CONFIRMED
        warnings = [STOP_WARNING]
        network_active = util.network_mb_per_day is not None and util.network_mb_per_day > t["network_mb_per_day_threshold"]
        if network_active:
            classification = POTENTIAL
            warnings.append(
                f"CPU is low but network traffic averages {util.network_mb_per_day:,.0f} MB/day "
                f"(> {t['network_mb_per_day_threshold']:g}); the instance may be serving network-bound traffic."
            )
        prod = is_production(res)
        if prod:
            warnings.append("Instance appears to be production (tag or name); stopping requires change approval.")

        score, missing = completeness({
            "cpu_metrics": True,
            "cpu_max_metrics": util.has_cpu_max,
            "network_metrics": util.network_mb_per_day is not None,
            "billing_cost": bool(rc and rc.monthly_cost > 0),
            "instance_type": res.instance_type is not None,
            "tags": res.tags is not None,
        })
        ev = instance_header_evidence(res, rc) + utilization_evidence(util) + [
            evidence("Idle thresholds", f"avg < {t['cpu_avg_threshold']:g}% and peak < {t['cpu_peak_threshold']:g}%",
                     "rule configuration"),
            evidence("Production indicator", "yes" if prod else "no", "inventory.tags / name"),
        ]
        savings = round(monthly, 2) if monthly is not None else None
        if method == "billed_non_positive":
            warnings.append(
                "Latest-period billed cost is not positive, so no savings are estimated and a list price was not used."
            )
        calc = {
            "method": method,
            "formula": "monthly savings = monthly compute cost of the instance x 100% (instance stopped)"
            if monthly is not None else None,
            "inputs": {"monthly_compute_cost": savings, "instance_type": res.instance_type},
            "source": source,
            "assumptions": [
                "A stopped instance incurs no On-Demand compute charges.",
                "Attached EBS volumes, Elastic IPs and snapshots continue to be billed and are not included.",
                "Reserved Instance or Savings Plan commitments may reduce realized savings.",
            ],
        }
        return self.draft(
            **common, classification=classification, risk_level="high" if prod else "medium",
            title=f"Idle EC2 instance {res.resource_id}",
            description=(
                f"{res.resource_id} ({res.instance_type or 'unknown type'}{', ' + res.name if res.name else ''}) "
                f"averaged {util.cpu_avg:.2f}% CPU (peak {util.cpu_peak:.2f}%) over {util.observed_days} days"
                + (
                    f". Latest-period billed cost is {money(rc.monthly_cost)}; no compute savings are estimated."
                    if method == "billed_non_positive"
                    else f" while costing {money(monthly)}/month."
                )
            ),
            recommended_action="Confirm with the owner that the instance is not needed, optionally create an AMI, "
                               "then stop the instance. Stopping interrupts any running workload.",
            evidence=ev, data_completeness=score, missing_data=missing, warnings=warnings,
            monthly_cost=rc.monthly_cost if rc else None, estimated_monthly_savings=savings,
            savings_calculation=calc, action_type="stop_instance", action_params={},
        )
