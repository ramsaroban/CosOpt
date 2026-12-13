from __future__ import annotations

import ast

import botocore.session
import pytest

from app.models import Finding, Remediation
from app.remediation.generator import build_plan
from app.remediation.simulator import SIMULATION_NOTICE, WorkflowError, approve, reject, simulate
from app.remediation.validators import (
    RemediationValidationError,
    validate_instance_id,
    validate_instance_type,
    validate_region,
    validate_volume_id,
)

IID, VID, REGION = "i-0a1b2c3d4e5f60002", "vol-0a1b2c3d4e5f60002", "us-east-1"


def finding(action_type, resource_id, region=REGION, params=None):
    return Finding(id=7, rule_id="R", action_type=action_type, resource_id=resource_id, region=region,
                   action_params=params or {})


# ------------------------------------------------------------- validation

@pytest.mark.parametrize("bad", ["", "i-123", "i-0A1B2C3D", "i-0a1b2c3d; rm -rf /", "vol-0a1b2c3d", "i-0a1b2c3d4e5f6000"])
def test_invalid_instance_ids_rejected(bad):
    with pytest.raises(RemediationValidationError):
        validate_instance_id(bad)


@pytest.mark.parametrize("bad", ["vol-xyz", "vol-0a1b2c3d4e5f60002 && echo", "i-0a1b2c3d", None])
def test_invalid_volume_ids_rejected(bad):
    with pytest.raises(RemediationValidationError):
        validate_volume_id(bad)


@pytest.mark.parametrize("bad", ["us-east-9", "US-EAST-1", "us-east-1; ls", "", None])
def test_invalid_regions_rejected(bad):
    with pytest.raises(RemediationValidationError):
        validate_region(bad)


def test_valid_values_accepted():
    assert validate_instance_id("i-0a1b2c3d") == "i-0a1b2c3d"
    assert validate_instance_id(IID) == IID
    assert validate_volume_id(VID) == VID
    assert validate_region("eu-west-1") == "eu-west-1"
    assert validate_instance_type("m5.xlarge") == "m5.xlarge"
    with pytest.raises(RemediationValidationError):
        validate_instance_type("m5.xlarge --dry-run")


# ------------------------------------------------------------- generation

def test_stop_instance_commands_are_resource_specific():
    plan = build_plan(finding("stop_instance", IID))
    commands = [s["command"] for s in plan.cli_steps]
    assert f"aws ec2 stop-instances --instance-ids {IID} --region {REGION} --dry-run" in commands
    assert f"aws ec2 stop-instances --instance-ids {IID} --region {REGION}" in commands
    assert not plan.destructive and plan.disruptive
    assert any("interrupted" in r for r in plan.risks)


def test_delete_volume_labels_destructive_step_and_snapshots_first():
    plan = build_plan(finding("delete_volume", VID))
    assert plan.destructive
    destructive_steps = [s for s in plan.cli_steps if s["destructive"]]
    assert len(destructive_steps) == 1
    assert destructive_steps[0]["command"] == f"aws ec2 delete-volume --volume-id {VID} --region {REGION}"
    assert destructive_steps[0]["description"].startswith("DESTRUCTIVE")
    order = [s["command"] for s in plan.cli_steps]
    assert order.index(next(c for c in order if "create-snapshot" in c)) < order.index(destructive_steps[0]["command"])


def test_snapshot_only_plan_never_deletes():
    plan = build_plan(finding("snapshot_volume", VID))
    assert not plan.destructive
    assert all("delete-volume" not in s["command"] for s in plan.cli_steps)
    assert "delete_volume" not in plan.boto3_code


def test_resize_plan_uses_validated_types():
    plan = build_plan(finding("resize_instance", IID, params={"current_instance_type": "m5.2xlarge",
                                                              "target_instance_type": "m5.xlarge"}))
    assert any("--instance-type Value=m5.xlarge" in s["command"] for s in plan.cli_steps)
    with pytest.raises(RemediationValidationError):
        build_plan(finding("resize_instance", IID, params={"current_instance_type": "m5.2xlarge",
                                                           "target_instance_type": "m5.xlarge; curl evil"}))


@pytest.mark.parametrize("action,rid,params", [
    ("stop_instance", IID, {}), ("delete_volume", VID, {}), ("snapshot_volume", VID, {}),
    ("resize_instance", IID, {"current_instance_type": "m5.2xlarge", "target_instance_type": "m5.xlarge"}),
])
def test_boto3_code_is_valid_python_dry_run_and_uses_real_api_operations(action, rid, params):
    plan = build_plan(finding(action, rid, params=params))
    tree = ast.parse(plan.boto3_code)
    assert "DRY_RUN = True" in plan.boto3_code
    assert f'"{rid}"' in plan.boto3_code and f'"{REGION}"' in plan.boto3_code
    # Every ec2.<method>() call must be a real EC2 operation in botocore's bundled (offline) service model.
    model = botocore.session.get_session().get_service_model("ec2")
    operations = {botocore.xform_name(op) for op in model.operation_names}
    called = {n.func.attr for n in ast.walk(tree)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and isinstance(n.func.value, ast.Name) and n.func.value.id == "ec2"}
    called.discard("get_waiter")
    assert called and called <= operations


def test_invalid_region_blocks_generation():
    with pytest.raises(RemediationValidationError):
        build_plan(finding("stop_instance", IID, region="moon-1"))
    with pytest.raises(RemediationValidationError):
        build_plan(finding("teleport_instance", IID))


# ------------------------------------------------------------- approval workflow and simulation

def _rem(db, destructive=False):
    plan = build_plan(finding("delete_volume" if destructive else "stop_instance", VID if destructive else IID))
    rem = Remediation(finding_id=1, run_id=1, resource_id=VID if destructive else IID, region=REGION,
                      action_type=plan.action_type, title=plan.title, destructive=plan.destructive,
                      disruptive=plan.disruptive, purpose=plan.purpose, expected_impact=plan.expected_impact,
                      risks=plan.risks, prerequisites=plan.prerequisites, cli_steps=plan.cli_steps,
                      boto3_code=plan.boto3_code, status="pending")
    from app.models import AnalysisRun
    db.add(AnalysisRun(id=1, status="completed"))
    db.add(Finding(id=1, run_id=1, rule_id="R", rule_name="R", category="c", classification="confirmed",
                   risk_level="medium", resource_id=rem.resource_id, resource_type="x", title="t", description="d",
                   recommended_action="a", data_completeness=1, confidence="high"))
    db.add(rem)
    db.commit()
    return rem


def test_simulation_requires_approval_and_never_claims_execution(db):
    rem = _rem(db)
    with pytest.raises(WorkflowError):
        simulate(db, rem)
    approve(db, rem, "alice", "ok", acknowledge_destructive=False)
    simulate(db, rem)
    assert rem.status == "simulated"
    assert all(entry["result"] == SIMULATION_NOTICE for entry in rem.simulation_log[:-1])
    assert "NOT modified" in rem.simulation_log[-1]["result"]
    with pytest.raises(WorkflowError):
        simulate(db, rem)  # cannot simulate twice


def test_destructive_approval_requires_acknowledgement(db):
    rem = _rem(db, destructive=True)
    with pytest.raises(WorkflowError, match="destructive"):
        approve(db, rem, "alice", None, acknowledge_destructive=False)
    approve(db, rem, "alice", None, acknowledge_destructive=True)
    assert rem.status == "approved"


def test_rejected_cannot_be_approved_or_simulated(db):
    rem = _rem(db)
    reject(db, rem, "bob", "not now")
    with pytest.raises(WorkflowError):
        approve(db, rem, "bob", None, False)
    with pytest.raises(WorkflowError):
        simulate(db, rem)
