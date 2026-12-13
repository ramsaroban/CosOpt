from __future__ import annotations

from app.aws_reference import EBS_GB_MONTH, PRICING_REFERENCE, RESOURCE_TYPE_EBS
from app.engine.context import AnalysisContext
from app.engine.rules.base import (
    CONFIRMED,
    INSUFFICIENT,
    POTENTIAL,
    PROTECTION_ATTRIBUTE_KEYS,
    PROTECTION_TAG_KEYS,
    SNAPSHOT_ATTRIBUTE_KEYS,
    FindingDraft,
    Rule,
    RuleMeta,
    billed_non_positive,
    completeness,
    evidence,
    is_truthy,
    money,
)
from app.models import Resource

SNAPSHOT_WARNING = (
    "A snapshot alone does not guarantee safe deletion: restoring creates a new volume ID, applications or "
    "launch templates may still reference this volume, and snapshot access depends on KMS keys and permissions."
)


class UnattachedEBSRule(Rule):
    meta = RuleMeta(
        rule_id="EBS-UNATTACHED-001",
        name="Unattached EBS volume",
        description="EBS volumes with no active attachment continue to incur storage charges.",
        category="unattached_storage",
        required_inputs=["inventory.resource_id", "inventory.region",
                         "inventory.attachment_state | inventory.attached_to | inventory.state"],
        optional_inputs=["billing.cost (by resource_id)", "inventory.size_gb", "inventory.volume_type",
                         "inventory.tags", "inventory.last_snapshot_date | snapshot_count", "inventory.created_at"],
        default_thresholds={"min_volume_age_days": 7},
        threshold_descriptions={
            "min_volume_age_days": "Volumes younger than this are reported as potential (may be pending attachment)."
        },
        default_risk_level="high",
        detection_logic=[
            "Attachment status is taken from inventory: attachment_state, else attached_to, else AWS volume "
            "state ('available' = unattached, 'in-use' = attached).",
            "Attached volumes produce no finding. Unknown status produces an insufficient-data finding.",
            "Volumes billed under an EBS usage type but absent from inventory produce an insufficient-data finding.",
            "Deletion is only recommended when snapshot status and tags (protection/ownership) are known and no "
            "protection marker is present; otherwise a non-destructive snapshot-and-review action is recommended.",
        ],
        savings_method="Billing run-rate for the volume in the latest billing period; if unbilled, size_gb x "
                       "reference GB-month price for the volume type (lower confidence).",
    )

    def evaluate(self, ctx: AnalysisContext, thresholds: dict[str, float]) -> list[FindingDraft]:
        findings = []
        for res in ctx.resources.values():
            if res.resource_type == RESOURCE_TYPE_EBS:
                finding = self._evaluate_volume(ctx, res, thresholds)
                if finding:
                    findings.append(finding)
        for rid, rc in ctx.costs.items():
            billed_as_ebs = rid.startswith("vol-") or any("EBS:Volume" in u for u in rc.usage_types)
            if billed_as_ebs and rid not in ctx.resources:
                findings.append(self._billed_only(ctx, rid))
        return findings

    @staticmethod
    def attachment_status(res: Resource) -> tuple[str | None, str]:
        if res.attachment_state in ("attached", "unattached"):
            return res.attachment_state, f"inventory.attachment_state = '{res.attachment_state}'"
        if res.attached_to:
            return "attached", f"inventory.attached_to = '{res.attached_to}'"
        if res.state == "available":
            return "unattached", "inventory.state = 'available' (AWS volume state meaning no attachment)"
        if res.state == "in-use":
            return "attached", "inventory.state = 'in-use' (AWS volume state meaning attached)"
        return None, "no attachment_state, attached_to or recognizable volume state in inventory"

    def _evaluate_volume(self, ctx: AnalysisContext, res: Resource, thresholds: dict[str, float]) -> FindingDraft | None:
        status, status_source = self.attachment_status(res)
        rc = ctx.cost_for(res.resource_id)
        common = dict(resource_id=res.resource_id, resource_type=RESOURCE_TYPE_EBS, region=res.region,
                      account_id=rc.account_id if rc else None)
        if status == "attached":
            return None
        if status is None:
            return self.draft(
                **common,
                classification=INSUFFICIENT,
                risk_level="low",
                title=f"Attachment status unknown for {res.resource_id}",
                description="The volume is in the inventory but its attachment status cannot be determined. "
                            "Billing data alone cannot establish whether a volume is unattached.",
                recommended_action="Provide attachment_state, attached_to or the AWS volume state "
                                   "(e.g. from 'aws ec2 describe-volumes') and re-run the analysis.",
                evidence=[evidence("Attachment status", "unknown", status_source),
                          evidence("Monthly cost (latest period)", money(rc.monthly_cost if rc else None), "billing")],
                data_completeness=0.25,
                missing_data=["attachment_state"],
                monthly_cost=rc.monthly_cost if rc else None,
            )

        attrs = res.attributes or {}
        snapshot_keys = [k for k in SNAPSHOT_ATTRIBUTE_KEYS if k in attrs]
        snapshot_known = bool(snapshot_keys)
        tags_known = res.tags is not None
        protection_attr = next((k for k in PROTECTION_ATTRIBUTE_KEYS if k in attrs), None)
        protected_tag = next(
            (k for k, v in (res.tags or {}).items() if k.lower() in PROTECTION_TAG_KEYS and v.lower() not in ("false", "no", "0")),
            None,
        )
        protected = protected_tag is not None or (protection_attr is not None and is_truthy(attrs[protection_attr]))

        age_days = None
        if res.created_at and ctx.reference_date:
            age_days = (ctx.reference_date - res.created_at).days

        # ---------------- savings
        savings, calc = self._savings(ctx, res, rc)

        checks = {
            "attachment_state": True,
            "billing_cost": bool(rc and rc.monthly_cost > 0),
            "size_and_type": bool(res.size_gb and res.volume_type),
            "tags": tags_known,
            "snapshot_status": snapshot_known,
            "created_at": res.created_at is not None,
        }
        score, missing = completeness(checks)
        size_text = f"{res.size_gb:g}" if res.size_gb else "?"

        ev = [
            evidence("Attachment status", "unattached", status_source),
            evidence("Volume state", res.state or "not provided", "inventory.state"),
            evidence("Volume type / size", f"{res.volume_type or '?'} / {size_text} GB", "inventory"),
            evidence("Monthly cost (latest period)", money(rc.monthly_cost if rc else None),
                     f"billing ({rc.line_items} line items)" if rc else "no matching billing records"),
            evidence("Volume age (days)", age_days if age_days is not None else "unknown", "inventory.created_at"),
            evidence("Snapshot information", {k: attrs[k] for k in snapshot_keys} or "not provided", "inventory"),
            evidence("Tags", res.tags if tags_known else "not provided", "inventory.tags"),
        ]
        if "last_attached_at" in attrs:
            ev.append(evidence("Last attached", attrs["last_attached_at"], "inventory.last_attached_at"))

        warnings = [SNAPSHOT_WARNING]
        classification = CONFIRMED
        min_age = thresholds["min_volume_age_days"]
        if age_days is not None and age_days < min_age:
            classification = POTENTIAL
            warnings.append(f"Volume is only {age_days} day(s) old (< {min_age:g}); it may be awaiting attachment.")

        title = f"Unattached EBS volume {res.resource_id}"
        if calc.get("method") == "billed_non_positive":
            warnings.append(
                "Latest-period billed cost is not positive, so no savings are estimated and a list price was not used."
            )
            description = (
                f"{res.resource_id} ({res.volume_type or 'unknown type'}, {size_text} GB) in {res.region} has "
                f"no active attachment. Its latest-period billed cost is {money(rc.monthly_cost)}, so no storage "
                "savings are estimated."
            )
        else:
            description = (
                f"{res.resource_id} ({res.volume_type or 'unknown type'}, {size_text} GB) in {res.region} has "
                f"no active attachment and still incurs storage charges."
            )

        if protected:
            marker = f"tag '{protected_tag}'" if protected_tag else f"attribute '{protection_attr}'"
            warnings.append(f"Volume is marked as protected ({marker}); savings are excluded from totals.")
            return self.draft(
                **common, classification=classification, risk_level="low", title=title, description=description,
                recommended_action=f"Volume is protected by {marker}. Confirm the retention requirement with the "
                                   "owner; no deletion is recommended.",
                evidence=ev, data_completeness=score, missing_data=missing, warnings=warnings,
                monthly_cost=rc.monthly_cost if rc else None, estimated_monthly_savings=savings,
                savings_calculation={**calc, "excluded_reason": f"protected ({marker})"},
                action_type=None,
            )

        if snapshot_known and tags_known:
            return self.draft(
                **common, classification=classification, risk_level="high", title=title, description=description,
                recommended_action="Confirm with the owner that the volume is no longer needed, create a final "
                                   "snapshot, then delete the volume. Deletion is irreversible.",
                evidence=ev, data_completeness=score, missing_data=missing, warnings=warnings,
                monthly_cost=rc.monthly_cost if rc else None, estimated_monthly_savings=savings,
                savings_calculation=calc, action_type="delete_volume", action_params={},
            )

        lacking = [n for n, ok in (("snapshot status", snapshot_known), ("tags (protection/ownership)", tags_known)) if not ok]
        warnings.append(f"Deletion is not recommended because {' and '.join(lacking)} information is missing.")
        return self.draft(
            **common, classification=classification, risk_level="medium", title=title, description=description,
            recommended_action=f"Do not delete yet: {' and '.join(lacking)} information is missing. Identify the "
                               "owner, create a snapshot as a precaution, and re-run the analysis with "
                               "snapshot and tag data before considering deletion.",
            evidence=ev, data_completeness=score, missing_data=missing, warnings=warnings,
            monthly_cost=rc.monthly_cost if rc else None, estimated_monthly_savings=savings,
            savings_calculation=calc, action_type="snapshot_volume", action_params={},
        )

    def _savings(self, ctx: AnalysisContext, res: Resource, rc) -> tuple[float | None, dict]:
        assumptions = [
            "Deleting the volume stops its recurring storage charge.",
            "Snapshot storage created before deletion is billed separately and is not deducted.",
        ]
        blocked = billed_non_positive(rc)
        if blocked:
            return None, blocked
        if rc and rc.monthly_cost > 0:
            return round(rc.monthly_cost, 2), {
                "method": "billing_run_rate",
                "formula": "monthly savings = billed cost of the volume in the latest billing period",
                "inputs": {"latest_period": rc.run_rate_period, "monthly_cost": round(rc.monthly_cost, 2)},
                "source": f"billing export ({rc.line_items} line items for {res.resource_id}); {rc.run_rate_method}",
                "assumptions": assumptions,
            }
        price = EBS_GB_MONTH.get(res.volume_type or "")
        if res.size_gb and price:
            value = round(res.size_gb * price, 2)
            return value, {
                "method": "reference_price_estimate",
                "formula": "monthly savings = size_gb x reference price per GB-month",
                "inputs": {"size_gb": res.size_gb, "volume_type": res.volume_type, "price_per_gb_month": price},
                "source": f"inventory size/type; {PRICING_REFERENCE}",
                "assumptions": assumptions + [
                    "No billing records matched this volume, so a reference list price is used; actual regional "
                    "price and provisioned IOPS/throughput charges may differ."
                ],
            }
        return None, {
            "method": "not_estimable",
            "formula": None,
            "inputs": {},
            "source": "no matching billing records and no size/volume type in inventory",
            "assumptions": ["Savings cannot be estimated without billing data or size and volume type."],
        }

    def _billed_only(self, ctx: AnalysisContext, rid: str) -> FindingDraft:
        rc = ctx.costs[rid]
        return self.draft(
            resource_id=rid, resource_type=RESOURCE_TYPE_EBS, region=rc.region, account_id=rc.account_id,
            classification=INSUFFICIENT, risk_level="low",
            title=f"EBS volume {rid} billed but missing from inventory",
            description=f"{rid} is billed ({money(rc.monthly_cost)}/month in {rc.run_rate_period}) but is not in the "
                        "resource inventory. Billing data alone cannot establish whether it is unattached.",
            recommended_action="Add this volume to the inventory upload (e.g. 'aws ec2 describe-volumes "
                               f"--volume-ids {rid}') and re-run the analysis.",
            evidence=[evidence("Monthly cost (latest period)", money(rc.monthly_cost), rc.run_rate_method),
                      evidence("Usage types", sorted(rc.usage_types) or "not provided", "billing.usage_type"),
                      evidence("Inventory record", "not found", "inventory")],
            data_completeness=0.33, missing_data=["inventory record", "attachment_state"],
            monthly_cost=rc.monthly_cost,
        )
