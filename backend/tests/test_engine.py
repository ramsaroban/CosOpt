from __future__ import annotations

import pytest

from app.engine.rules import RULES_BY_ID
from app.engine.rules.base import FindingDraft
from app.engine.runner import ThresholdError, evaluate, resolve_thresholds
from app.engine.savings import apply_savings_counting, dedupe_findings
from tests.factories import INSTANCE, VOLUME, bill, context, instance, metrics, volume

T = resolve_thresholds(None)


def run_rule(rule_id, ctx, **overrides):
    return RULES_BY_ID[rule_id].evaluate(ctx, {**T[rule_id], **overrides})


# ------------------------------------------------------------- matching

def test_resource_to_billing_matching_and_run_rate():
    ctx = context(
        billing=[bill(INSTANCE, 60, "2026-10"), bill(INSTANCE, 69.12, "2026-11"), bill(INSTANCE, 0.88, "2026-11"),
                 bill(None, 500, "2026-11", service="AWS Data Transfer")],
        resources=[instance()],
    )
    rc = ctx.cost_for(INSTANCE)
    assert rc.total_cost == pytest.approx(130.0)
    assert rc.monthly_cost == pytest.approx(70.0)  # latest period only
    assert rc.cost_by_period == {"2026-10": 60, "2026-11": pytest.approx(70.0)}
    assert ctx.total_spend == pytest.approx(630.0)
    assert ctx.latest_period == "2026-11"


def test_resource_without_charges_in_latest_period_has_zero_run_rate():
    ctx = context(billing=[bill(VOLUME, 50, "2026-10"), bill(INSTANCE, 70, "2026-11")])
    assert ctx.cost_for(VOLUME).monthly_cost == 0.0


# ------------------------------------------------------------- Rule 1: unattached EBS

def test_unattached_ebs_with_full_info_recommends_delete_and_uses_billing():
    vol = volume(tags={"Owner": "data"}, attributes={"last_snapshot_date": "2026-10-01"})
    findings = run_rule("EBS-UNATTACHED-001", context(billing=[bill(VOLUME, 50.0)], resources=[vol]))
    assert len(findings) == 1
    f = findings[0]
    assert (f.classification, f.action_type, f.risk_level) == ("confirmed", "delete_volume", "high")
    assert f.estimated_monthly_savings == 50.0
    assert f.savings_calculation["method"] == "billing_run_rate"
    assert any("snapshot alone does not guarantee" in w.lower() for w in f.warnings)


def test_unattached_ebs_missing_protection_info_does_not_recommend_delete():
    f = run_rule("EBS-UNATTACHED-001", context(billing=[bill(VOLUME, 50.0)], resources=[volume()]))[0]
    assert f.action_type == "snapshot_volume"
    assert "Do not delete" in f.recommended_action
    assert "tags" in f.missing_data and "snapshot_status" in f.missing_data


def test_unattached_ebs_derived_from_state_and_reference_price_fallback():
    vol = volume(attachment=None, state="available", size=200, vtype="gp3")
    f = run_rule("EBS-UNATTACHED-001", context(resources=[vol]))[0]
    assert "state = 'available'" in f.evidence[0]["source"]
    assert f.estimated_monthly_savings == pytest.approx(16.0)  # 200 GB x $0.08
    assert f.savings_calculation["method"] == "reference_price_estimate"


def test_attached_volume_produces_no_finding():
    vol = volume(attachment="attached", state="in-use")
    assert run_rule("EBS-UNATTACHED-001", context(billing=[bill(VOLUME, 8)], resources=[vol])) == []


def test_unknown_attachment_and_billed_only_volumes_are_insufficient_data():
    unknown = volume(resource_id="vol-0a1b2c3d4e5f60004", attachment=None, state=None)
    ctx = context(billing=[bill("vol-0a1b2c3d4e5f60005", 12, usage_type="EBS:VolumeUsage.gp3")], resources=[unknown])
    findings = {f.resource_id: f for f in run_rule("EBS-UNATTACHED-001", ctx)}
    assert findings["vol-0a1b2c3d4e5f60004"].classification == "insufficient_data"
    assert findings["vol-0a1b2c3d4e5f60005"].classification == "insufficient_data"
    assert findings["vol-0a1b2c3d4e5f60005"].estimated_monthly_savings is None


def test_protected_volume_savings_excluded():
    vol = volume(tags={"DoNotDelete": "true"}, attributes={"snapshot_count": 3})
    drafts = run_rule("EBS-UNATTACHED-001", context(billing=[bill(VOLUME, 50)], resources=[vol]))
    apply_savings_counting(drafts)
    assert drafts[0].action_type is None
    assert drafts[0].savings_counted is False


def test_recent_volume_is_potential():
    from datetime import datetime
    vol = volume(created=datetime(2026, 11, 28), tags={}, attributes={"snapshot_count": 0})
    f = run_rule("EBS-UNATTACHED-001", context(billing=[bill(VOLUME, 5)], resources=[vol]))[0]
    assert f.classification == "potential"


# ------------------------------------------------------------- Rule 2: idle EC2

def test_idle_ec2_detected_with_billing_savings():
    ctx = context(billing=[bill(INSTANCE, 70.08)], resources=[instance()], utilization=metrics(cpu=1.5, cpu_max=4))
    f = run_rule("EC2-IDLE-001", ctx)[0]
    assert (f.classification, f.action_type, f.risk_level) == ("confirmed", "stop_instance", "medium")
    assert f.estimated_monthly_savings == pytest.approx(70.08)
    assert any("interrupts" in w for w in f.warnings)


def test_idle_threshold_is_configurable():
    ctx = context(resources=[instance()], utilization=metrics(cpu=4.0, cpu_max=8))
    assert run_rule("EC2-IDLE-001", ctx)  # 4% < default 5%
    assert run_rule("EC2-IDLE-001", ctx, cpu_avg_threshold=3.0) == []


def test_idle_requires_sufficient_observation_period():
    ctx = context(resources=[instance()], utilization=metrics(days=3, cpu=1.0))
    f = run_rule("EC2-IDLE-001", ctx)[0]
    assert f.classification == "insufficient_data"
    assert f.estimated_monthly_savings is None
    assert "3 day(s)" in f.description


def test_missing_utilization_is_reported_not_invented():
    f = run_rule("EC2-IDLE-001", context(billing=[bill(INSTANCE, 70)], resources=[instance()]))[0]
    assert f.classification == "insufficient_data"
    assert "No utilization metrics" in f.description


def test_well_utilized_and_stopped_instances_produce_no_idle_finding():
    busy = context(resources=[instance()], utilization=metrics(cpu=55, cpu_max=85, memory=60))
    stopped = context(resources=[instance(state="stopped")], utilization=metrics(cpu=0.0))
    assert run_rule("EC2-IDLE-001", busy) == []
    assert run_rule("EC2-IDLE-001", stopped) == []


def test_idle_with_network_activity_is_potential_and_prod_is_high_risk():
    ctx = context(resources=[instance(tags={"Environment": "production"})],
                  utilization=metrics(cpu=1.0, network_bytes=2 * 1024**3))
    f = run_rule("EC2-IDLE-001", ctx)[0]
    assert f.classification == "potential"
    assert f.risk_level == "high"


def test_idle_savings_reference_price_fallback():
    f = run_rule("EC2-IDLE-001", context(resources=[instance(instance_type="m5.large")], utilization=metrics()))[0]
    assert f.estimated_monthly_savings == pytest.approx(0.096 * 730, rel=1e-3)
    assert f.savings_calculation["method"] == "reference_price_estimate"


def test_zero_or_credit_billing_is_not_replaced_with_list_price():
    idle = run_rule("EC2-IDLE-001", context(billing=[bill(INSTANCE, 0)], resources=[instance()], utilization=metrics()))[0]
    apply_savings_counting([idle])
    assert idle.monthly_cost == 0
    assert idle.estimated_monthly_savings is None
    assert idle.savings_calculation["method"] == "billed_non_positive"
    assert idle.savings_counted is False

    vol = volume(tags={}, attributes={"snapshot_count": 1})
    ebs = run_rule("EBS-UNATTACHED-001", context(billing=[bill(VOLUME, -5)], resources=[vol]))[0]
    assert ebs.estimated_monthly_savings is None
    assert ebs.savings_calculation["method"] == "billed_non_positive"
    assert "incurs storage charges" not in ebs.description

    rid = "i-0a1b2c3d4e5f60004"
    under = run_rule("EC2-UNDERUTIL-001", context(
        billing=[bill(rid, 0)],
        resources=[instance(resource_id=rid, instance_type="m5.2xlarge")],
        utilization=metrics(resource_id=rid, cpu=10, cpu_max=20, memory=15, memory_max=25),
    ))[0]
    assert under.estimated_monthly_savings is None
    assert under.savings_calculation["method"] == "billed_non_positive"


# ------------------------------------------------------------- Rule 3: underutilized EC2

def test_underutilized_without_memory_gives_no_resize_or_savings():
    ctx = context(resources=[instance(instance_type="c5.xlarge")], utilization=metrics(cpu=8, cpu_max=20))
    f = run_rule("EC2-UNDERUTIL-001", ctx)[0]
    assert f.action_type is None and f.estimated_monthly_savings is None
    assert "memory" in f.recommended_action.lower()


def test_underutilized_with_low_memory_recommends_downsize_using_billing_ratio():
    ctx = context(billing=[bill(INSTANCE, 280.32)], resources=[instance(instance_type="m5.2xlarge")],
                  utilization=metrics(cpu=12, cpu_max=25, memory=22, memory_max=30))
    f = run_rule("EC2-UNDERUTIL-001", ctx)[0]
    assert f.classification == "potential"
    assert f.action_params == {"current_instance_type": "m5.2xlarge", "target_instance_type": "m5.xlarge"}
    assert f.estimated_monthly_savings == pytest.approx(140.16)  # 280.32 x (1 - 0.192/0.384)


def test_underutilized_skips_when_memory_busy_or_projection_too_high():
    busy_mem = context(resources=[instance(instance_type="m5.2xlarge")], utilization=metrics(cpu=12, cpu_max=25, memory=70))
    high_peak = context(resources=[instance(instance_type="m5.2xlarge")],
                        utilization=metrics(cpu=15, cpu_max=45, memory=20, memory_max=30))
    assert run_rule("EC2-UNDERUTIL-001", busy_mem) == []
    assert run_rule("EC2-UNDERUTIL-001", high_peak) == []  # 45% x 2 = 90% projected > 80%


# ------------------------------------------------------------- Rule 4: high cost

def test_high_cost_is_informational_without_savings():
    billing = [bill(f"i-0a1b2c3d4e5f6000{n}", 70) for n in range(1, 6)] + [bill("i-0a1b2c3d4e5f60009", 735.84)]
    findings = run_rule("COST-HIGH-001", context(billing=billing))
    assert [f.resource_id for f in findings] == ["i-0a1b2c3d4e5f60009"]
    assert findings[0].classification == "informational"
    assert findings[0].estimated_monthly_savings is None


# ------------------------------------------------------------- de-duplication and full evaluation

def _draft(rule_id, rid, savings, classification="confirmed"):
    return FindingDraft(rule_id=rule_id, rule_name=rule_id, category="c", classification=classification,
                        risk_level="medium", resource_id=rid, resource_type="ec2_instance", region="us-east-1",
                        account_id=None, title="t", description="d", recommended_action="a", evidence=[],
                        data_completeness=1.0, estimated_monthly_savings=savings)


def test_duplicate_findings_prevented_and_savings_counted_once():
    drafts = [_draft("A", "i-1", 50), _draft("A", "i-1", 50), _draft("B", "i-1", 80, "potential")]
    unique, dropped = dedupe_findings(drafts)
    assert dropped == 1 and len(unique) == 2
    apply_savings_counting(unique)
    counted = [d for d in unique if d.savings_counted]
    assert len(counted) == 1 and counted[0].rule_id == "A"  # confirmed wins over larger potential
    assert any("not counted" in w for w in unique[1].warnings)


def test_idle_instance_not_also_flagged_as_underutilized():
    ctx = context(billing=[bill(INSTANCE, 70)], resources=[instance()],
                  utilization=metrics(cpu=1.0, cpu_max=3, memory=10, memory_max=12))
    drafts, _ = evaluate(ctx, T)
    rules = {d.rule_id for d in drafts if d.resource_id == INSTANCE}
    assert "EC2-IDLE-001" in rules and "EC2-UNDERUTIL-001" not in rules


def test_threshold_validation():
    assert resolve_thresholds({"EC2-IDLE-001": {"cpu_avg_threshold": 3}})["EC2-IDLE-001"]["cpu_avg_threshold"] == 3.0
    with pytest.raises(ThresholdError):
        resolve_thresholds({"NOPE": {}})
    with pytest.raises(ThresholdError):
        resolve_thresholds({"EC2-IDLE-001": {"bogus": 1}})
    with pytest.raises(ThresholdError):
        resolve_thresholds({"EC2-IDLE-001": {"cpu_avg_threshold": -1}})


def test_evaluation_is_deterministic():
    def build():
        return context(billing=[bill(INSTANCE, 70), bill(VOLUME, 50)], resources=[instance(), volume()],
                       utilization=metrics(cpu=1.0))
    first = [(d.rule_id, d.resource_id, d.estimated_monthly_savings) for d in evaluate(build(), T)[0]]
    second = [(d.rule_id, d.resource_id, d.estimated_monthly_savings) for d in evaluate(build(), T)[0]]
    assert first == second
