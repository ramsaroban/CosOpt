from __future__ import annotations

from app.aws_reference import EC2_ON_DEMAND, HOURS_PER_MONTH, PRICING_REFERENCE, RESOURCE_TYPE_EC2, downsize_target
from app.engine.context import AnalysisContext
from app.engine.rules.base import (
    POTENTIAL,
    FindingDraft,
    Rule,
    RuleMeta,
    billed_non_positive,
    completeness,
    evidence,
    money,
)
from app.engine.rules.ec2_common import instance_header_evidence, is_production, sufficiency_problem, utilization_evidence
from app.models import Resource

RESIZE_WARNING = (
    "Resizing requires stopping and starting the instance (downtime). Validate application performance after "
    "the change; this is a recommendation, not a confirmed saving."
)


class UnderutilizedEC2Rule(Rule):
    meta = RuleMeta(
        rule_id="EC2-UNDERUTIL-001",
        name="Underutilized EC2 instance",
        description="Running instances whose CPU and memory usage indicate overprovisioning.",
        category="rightsizing",
        required_inputs=["inventory.state = running", "inventory.instance_type",
                         "utilization.cpu_avg over >= min_observation_days",
                         "utilization.memory_avg (required for a resize recommendation)"],
        optional_inputs=["billing.cost (by resource_id)", "utilization.cpu_max", "utilization.memory_max"],
        default_thresholds={
            "cpu_avg_threshold": 20.0,
            "cpu_peak_threshold": 50.0,
            "memory_avg_threshold": 40.0,
            "memory_peak_threshold": 60.0,
            "min_observation_days": 7.0,
            "max_projected_utilization": 80.0,
        },
        threshold_descriptions={
            "cpu_avg_threshold": "Average CPU % below which an instance is a rightsizing candidate.",
            "cpu_peak_threshold": "Peak CPU % must also stay below this value.",
            "memory_avg_threshold": "Average memory % must be below this value to recommend downsizing.",
            "memory_peak_threshold": "Peak memory % must be below this value to recommend downsizing.",
            "min_observation_days": "Minimum distinct days of utilization data required.",
            "max_projected_utilization": "Projected peak CPU/memory on the smaller type must stay below this %.",
        },
        default_risk_level="medium",
        detection_logic=[
            "Evaluates running instances with sufficient CPU history that were not flagged as idle.",
            "Candidate when average CPU < cpu_avg_threshold AND peak CPU < cpu_peak_threshold.",
            "Without memory metrics no resize is recommended: the finding asks for memory data and carries no savings.",
            "With memory metrics, downsizing requires average memory < memory_avg_threshold and peak memory < "
            "memory_peak_threshold.",
            "Target is one size smaller in the same family; projected peaks (scaled by vCPU and memory ratios) "
            "must stay below max_projected_utilization.",
            "Rightsizing findings are always 'potential' recommendations, never confirmed savings.",
        ],
        savings_method="Billed monthly cost x (1 - target hourly price / current hourly price); reference prices "
                       "x 730 h when unbilled. Not estimated when either type is missing from the price table.",
    )

    def evaluate(self, ctx: AnalysisContext, thresholds: dict[str, float]) -> list[FindingDraft]:
        idle_ids = ctx.flagged.get("EC2-IDLE-001", set())
        findings = []
        for res in ctx.resources.values():
            if res.resource_type != RESOURCE_TYPE_EC2 or res.state != "running" or res.resource_id in idle_ids:
                continue
            finding = self._evaluate(ctx, res, thresholds)
            if finding:
                findings.append(finding)
        return findings

    def _evaluate(self, ctx: AnalysisContext, res: Resource, t: dict[str, float]) -> FindingDraft | None:
        util = ctx.utilization.get(res.resource_id)
        if sufficiency_problem(util, t["min_observation_days"]):
            return None  # reported as insufficient data by EC2-IDLE-001
        if not (util.cpu_avg < t["cpu_avg_threshold"] and (util.cpu_peak or 0) < t["cpu_peak_threshold"]):
            return None

        rc = ctx.cost_for(res.resource_id)
        common = dict(resource_id=res.resource_id, resource_type=RESOURCE_TYPE_EC2, region=res.region,
                      account_id=rc.account_id if rc else None, classification=POTENTIAL)
        ev = instance_header_evidence(res, rc) + utilization_evidence(util) + [
            evidence("CPU thresholds", f"avg < {t['cpu_avg_threshold']:g}% and peak < {t['cpu_peak_threshold']:g}%",
                     "rule configuration"),
        ]
        cpu_text = f"averaged {util.cpu_avg:.2f}% CPU (peak {util.cpu_peak:.2f}%) over {util.observed_days} days"

        if util.memory_avg is None:
            return self.draft(
                **common, risk_level="low",
                title=f"Possible overprovisioning on {res.resource_id} (memory data required)",
                description=f"{res.resource_id} ({res.instance_type or 'unknown type'}) {cpu_text}, but no memory "
                            "metrics are available. CPU alone is not sufficient to recommend a smaller instance.",
                recommended_action="Collect memory metrics (CloudWatch agent 'mem_used_percent') for at least "
                                   f"{t['min_observation_days']:g} days, upload them, and re-run the analysis.",
                evidence=ev, data_completeness=0.5, missing_data=["memory utilization"],
                warnings=["No resize recommendation is made without memory data."],
                monthly_cost=rc.monthly_cost if rc else None,
                savings_calculation={"method": "not_estimable", "formula": None, "inputs": {},
                                     "source": "memory metrics missing",
                                     "assumptions": ["Savings are only estimated once a resize target is justified."]},
            )

        memory_peak = util.memory_peak if util.memory_peak is not None else util.memory_avg
        if util.memory_avg >= t["memory_avg_threshold"] or memory_peak >= t["memory_peak_threshold"]:
            return None  # memory is in use: not a downsizing candidate

        current = res.instance_type
        target = downsize_target(current) if current else None
        cur_spec, tgt_spec = EC2_ON_DEMAND.get(current or ""), EC2_ON_DEMAND.get(target or "")
        prod = is_production(res)
        warnings = [RESIZE_WARNING] + (["Instance appears to be production; schedule a maintenance window."] if prod else [])

        if not (cur_spec and tgt_spec):
            return self.draft(
                **common, risk_level="low",
                title=f"Underutilized EC2 instance {res.resource_id} (manual review)",
                description=f"{res.resource_id} {cpu_text} with {util.memory_avg:.1f}% average memory, but instance "
                            f"type {current or 'unknown'} has no smaller size in the reference price table.",
                recommended_action="Review instance families/sizes manually (e.g. AWS Compute Optimizer).",
                evidence=ev, data_completeness=0.67, missing_data=["pricing for current/target instance type"],
                warnings=warnings, monthly_cost=rc.monthly_cost if rc else None,
                savings_calculation={"method": "not_estimable", "formula": None, "inputs": {"instance_type": current},
                                     "source": "instance type not in reference price table", "assumptions": []},
            )

        cpu_ratio = cur_spec[1] / tgt_spec[1]
        mem_ratio = cur_spec[2] / tgt_spec[2]
        projected_cpu = (util.cpu_peak or util.cpu_avg) * cpu_ratio
        projected_mem = memory_peak * mem_ratio
        ev += [
            evidence("Memory thresholds",
                     f"avg < {t['memory_avg_threshold']:g}% and peak < {t['memory_peak_threshold']:g}%", "rule configuration"),
            evidence("Suggested target type", target, "same family, one size smaller"),
            evidence("Projected peak CPU on target (%)", round(projected_cpu, 1),
                     f"peak CPU x {cur_spec[1]}/{tgt_spec[1]} vCPU"),
            evidence("Projected peak memory on target (%)", round(projected_mem, 1),
                     f"peak memory x {cur_spec[2]:g}/{tgt_spec[2]:g} GiB"),
        ]
        if max(projected_cpu, projected_mem) >= t["max_projected_utilization"]:
            return None  # downsizing would leave too little headroom

        price_ratio = tgt_spec[0] / cur_spec[0]
        blocked = billed_non_positive(rc)
        if rc and rc.monthly_cost > 0:
            savings = round(rc.monthly_cost * (1 - price_ratio), 2)
            calc = {
                "method": "billing_x_price_ratio",
                "formula": "monthly savings = billed monthly cost x (1 - target price / current price)",
                "inputs": {"monthly_cost": round(rc.monthly_cost, 2), "current_type": current, "target_type": target,
                           "current_hourly": cur_spec[0], "target_hourly": tgt_spec[0]},
                "source": f"billing export ({rc.line_items} line items); {PRICING_REFERENCE}",
            }
        elif blocked:
            savings = None
            calc = blocked
            warnings.append(
                "Latest-period billed cost is not positive, so no savings are estimated and a list price was not used."
            )
        else:
            savings = round((cur_spec[0] - tgt_spec[0]) * HOURS_PER_MONTH, 2)
            calc = {
                "method": "reference_price_estimate",
                "formula": "monthly savings = (current hourly - target hourly) x 730 h",
                "inputs": {"current_type": current, "target_type": target,
                           "current_hourly": cur_spec[0], "target_hourly": tgt_spec[0]},
                "source": PRICING_REFERENCE,
            }
        calc["assumptions"] = [
            "Price ratio between instance sizes is taken from reference On-Demand prices; regional and discounted "
            "(RI/Savings Plan) rates scale similarly.",
            "Workload fits the smaller instance as projected from observed peaks.",
        ]
        score, missing = completeness({
            "cpu_metrics": True, "memory_metrics": True, "cpu_max_metrics": util.has_cpu_max,
            "billing_cost": bool(rc and rc.monthly_cost > 0), "instance_type": True,
        })
        return self.draft(
            **common, risk_level="high" if prod else "medium",
            title=f"Rightsize {res.resource_id} from {current} to {target}",
            description=(
                f"{res.resource_id} {cpu_text} with {util.memory_avg:.1f}% average memory. "
                + (
                    f"Latest-period billed cost is {money(rc.monthly_cost)}, so no rightsizing savings are estimated."
                    if savings is None
                    else f"Moving to {target} would cost about {money(savings)}/month less."
                )
            ),
            recommended_action=f"Validate with the owner, then resize from {current} to {target} during a maintenance "
                               "window (stop, change type, start) and monitor performance.",
            evidence=ev, data_completeness=score, missing_data=missing, warnings=warnings,
            monthly_cost=rc.monthly_cost if rc else None, estimated_monthly_savings=savings,
            savings_calculation=calc, action_type="resize_instance",
            action_params={"current_instance_type": current, "target_instance_type": target},
        )
