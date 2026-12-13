"""Deterministic AWS CLI and Boto3 generation from fixed templates.

Commands are built only from fixed templates plus values that passed strict validation
(resource ID / region / instance type patterns). No user-supplied text is ever placed
in a command. Generated scripts default to DryRun=True and are never executed by CosOpt.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models import AnalysisRun, Finding, Remediation
from app.remediation.validators import (
    RemediationValidationError,
    validate_instance_id,
    validate_instance_type,
    validate_region,
    validate_volume_id,
)

SUPPORTED_ACTIONS = ("stop_instance", "delete_volume", "snapshot_volume", "resize_instance")


@dataclass
class RemediationPlan:
    action_type: str
    title: str
    destructive: bool
    disruptive: bool
    purpose: str
    expected_impact: str
    risks: list[str]
    prerequisites: list[str]
    cli_steps: list[dict] = field(default_factory=list)
    boto3_code: str = ""


def _step(n: int, description: str, command: str, destructive: bool = False, optional: bool = False) -> dict:
    return {"step": n, "description": description, "command": command, "destructive": destructive, "optional": optional}


def _header(finding: Finding, action: str) -> str:
    return (
        f'"""CosOpt generated remediation - REVIEW BEFORE USE.\n\n'
        f"Finding {finding.id} ({finding.rule_id}): {action}\n"
        f"Generated for review only. CosOpt never executes this script.\n"
        f'DRY_RUN defaults to True; set it to False only after review and approval.\n"""\n'
        f"import boto3\nfrom botocore.exceptions import ClientError\n\n"
    )


_DRY_RUN_HANDLER = (
    "    except ClientError as err:\n"
    '        if err.response["Error"]["Code"] == "DryRunOperation":\n'
    '            print("Dry run succeeded: permissions verified, no changes were made.")\n'
    "        else:\n"
    "            raise\n\n\n"
    'if __name__ == "__main__":\n'
    "    main()\n"
)


def _stop_instance(f: Finding) -> RemediationPlan:
    iid, region = validate_instance_id(f.resource_id), validate_region(f.region)
    code = _header(f, f"stop EC2 instance {iid} in {region}") + (
        f'REGION = "{region}"\nINSTANCE_ID = "{iid}"\nDRY_RUN = True\n\n'
        'ec2 = boto3.client("ec2", region_name=REGION)\n\n\n'
        "def main() -> None:\n"
        "    try:\n"
        "        response = ec2.stop_instances(InstanceIds=[INSTANCE_ID], DryRun=DRY_RUN)\n"
        '        for change in response["StoppingInstances"]:\n'
        "            print(f\"{change['InstanceId']}: {change['PreviousState']['Name']} -> "
        "{change['CurrentState']['Name']}\")\n"
    ) + _DRY_RUN_HANDLER
    return RemediationPlan(
        action_type="stop_instance",
        title=f"Stop idle EC2 instance {iid}",
        destructive=False,
        disruptive=True,
        purpose="Stop compute charges for an instance with consistently low utilization.",
        expected_impact=f"Instance {iid} stops; On-Demand compute charges end. EBS volumes are retained and still billed. "
                        "The instance can be started again later.",
        risks=[
            "Any workload running on the instance is interrupted.",
            "Instance-store (ephemeral) data is lost.",
            "The public IPv4 address changes on restart unless an Elastic IP is attached.",
            "Auto Scaling groups may replace a stopped instance.",
        ],
        prerequisites=["Owner confirmation that the instance is not needed.",
                       "Optional: create an AMI backup (step 1)."],
        cli_steps=[
            _step(1, "Optional backup: create an AMI without rebooting",
                  f'aws ec2 create-image --instance-id {iid} --name "cosopt-pre-stop-{iid}" --no-reboot --region {region}',
                  optional=True),
            _step(2, "Dry run: verify permissions without making changes",
                  f"aws ec2 stop-instances --instance-ids {iid} --region {region} --dry-run"),
            _step(3, "Stop the instance", f"aws ec2 stop-instances --instance-ids {iid} --region {region}"),
        ],
        boto3_code=code,
    )


def _verify_volume_step(vid: str, region: str) -> dict:
    return _step(1, "Re-verify the volume is still unattached",
                 f"aws ec2 describe-volumes --volume-ids {vid} --region {region} "
                 f'--query "Volumes[0].{{State:State,Attachments:Attachments}}"')


def _snapshot_step(n: int, vid: str, region: str) -> dict:
    return _step(n, "Create a snapshot and wait for it to complete",
                 f'SNAPSHOT_ID=$(aws ec2 create-snapshot --volume-id {vid} --region {region} '
                 f'--description "CosOpt pre-deletion snapshot of {vid}" --query SnapshotId --output text) && '
                 f'aws ec2 wait snapshot-completed --snapshot-ids "$SNAPSHOT_ID" --region {region}')


def _volume_code_prefix(f: Finding, vid: str, region: str, action: str) -> str:
    return _header(f, action) + (
        f'REGION = "{region}"\nVOLUME_ID = "{vid}"\nDRY_RUN = True\n\n'
        'ec2 = boto3.client("ec2", region_name=REGION)\n\n\n'
        "def main() -> None:\n"
        "    try:\n"
        '        volume = ec2.describe_volumes(VolumeIds=[VOLUME_ID])["Volumes"][0]\n'
        '        if volume["Attachments"]:\n'
        '            raise SystemExit(f"{VOLUME_ID} is attached; aborting.")\n'
        "        snapshot = ec2.create_snapshot(\n"
        '            VolumeId=VOLUME_ID, Description=f"CosOpt snapshot of {VOLUME_ID}", DryRun=DRY_RUN\n'
        "        )\n"
        '        ec2.get_waiter("snapshot_completed").wait(SnapshotIds=[snapshot["SnapshotId"]])\n'
        "        print(f\"Snapshot {snapshot['SnapshotId']} completed.\")\n"
    )


def _snapshot_volume(f: Finding) -> RemediationPlan:
    vid, region = validate_volume_id(f.resource_id), validate_region(f.region)
    code = _volume_code_prefix(f, vid, region, f"snapshot unattached EBS volume {vid} in {region}") + _DRY_RUN_HANDLER
    return RemediationPlan(
        action_type="snapshot_volume",
        title=f"Snapshot unattached EBS volume {vid} (no deletion)",
        destructive=False,
        disruptive=False,
        purpose="Preserve the data on an unattached volume while dependency and protection information is gathered.",
        expected_impact="A snapshot is created. The volume is NOT deleted, so no savings are realized by this step.",
        risks=["Snapshot storage is billed separately.",
               "A snapshot alone does not guarantee safe deletion later."],
        prerequisites=["Identify the volume owner.", "Provide snapshot and tag data and re-run the analysis."],
        cli_steps=[_verify_volume_step(vid, region), _snapshot_step(2, vid, region)],
        boto3_code=code,
    )


def _delete_volume(f: Finding) -> RemediationPlan:
    vid, region = validate_volume_id(f.resource_id), validate_region(f.region)
    code = _volume_code_prefix(f, vid, region, f"snapshot then DELETE EBS volume {vid} in {region}") + (
        "        ec2.delete_volume(VolumeId=VOLUME_ID, DryRun=DRY_RUN)\n"
        '        print(f"Deleted {VOLUME_ID}.")\n'
    ) + _DRY_RUN_HANDLER
    return RemediationPlan(
        action_type="delete_volume",
        title=f"Delete unattached EBS volume {vid}",
        destructive=True,
        disruptive=False,
        purpose="Eliminate recurring storage charges for a volume with no active attachment.",
        expected_impact=f"Volume {vid} is permanently deleted after a final snapshot. Its storage charge ends; "
                        "snapshot storage is billed separately.",
        risks=[
            "DESTRUCTIVE: deletion is irreversible. Data not captured in a snapshot is lost.",
            "A snapshot alone does not guarantee safe deletion: restores create a new volume ID, and "
            "launch templates, scripts or DR runbooks may still reference this volume.",
            "Encrypted snapshots require access to the same KMS key to restore.",
        ],
        prerequisites=["Owner confirmation that the data is no longer needed.",
                       "Verified final snapshot (step 2).", "Explicit acknowledgement of a destructive action."],
        cli_steps=[
            _verify_volume_step(vid, region),
            _snapshot_step(2, vid, region),
            _step(3, "Dry run: verify permissions without deleting",
                  f"aws ec2 delete-volume --volume-id {vid} --region {region} --dry-run"),
            _step(4, "DESTRUCTIVE: delete the volume",
                  f"aws ec2 delete-volume --volume-id {vid} --region {region}", destructive=True),
        ],
        boto3_code=code,
    )


def _resize_instance(f: Finding) -> RemediationPlan:
    iid, region = validate_instance_id(f.resource_id), validate_region(f.region)
    current = validate_instance_type(f.action_params.get("current_instance_type"))
    target = validate_instance_type(f.action_params.get("target_instance_type"))
    code = _header(f, f"resize EC2 instance {iid} from {current} to {target} in {region}") + (
        f'REGION = "{region}"\nINSTANCE_ID = "{iid}"\nTARGET_TYPE = "{target}"\nDRY_RUN = True\n\n'
        'ec2 = boto3.client("ec2", region_name=REGION)\n\n\n'
        "def main() -> None:\n"
        "    try:\n"
        "        ec2.stop_instances(InstanceIds=[INSTANCE_ID], DryRun=DRY_RUN)\n"
        '        ec2.get_waiter("instance_stopped").wait(InstanceIds=[INSTANCE_ID])\n'
        '        ec2.modify_instance_attribute(InstanceId=INSTANCE_ID, InstanceType={"Value": TARGET_TYPE}, DryRun=DRY_RUN)\n'
        "        ec2.start_instances(InstanceIds=[INSTANCE_ID], DryRun=DRY_RUN)\n"
        '        print(f"{INSTANCE_ID} resized to {TARGET_TYPE}.")\n'
    ) + _DRY_RUN_HANDLER
    return RemediationPlan(
        action_type="resize_instance",
        title=f"Resize {iid} from {current} to {target}",
        destructive=False,
        disruptive=True,
        purpose="Reduce cost of an overprovisioned instance while keeping headroom for observed peaks.",
        expected_impact=f"Instance {iid} restarts as {target}. Hourly cost falls; available vCPU/memory is reduced.",
        risks=["Requires a stop/start: the workload is unavailable during the change.",
               "Performance may degrade if load exceeds the observed window.",
               "Public IPv4 changes unless an Elastic IP is attached."],
        prerequisites=["Owner approval and a maintenance window.", "Recent backup/AMI."],
        cli_steps=[
            _step(1, "Dry run: verify permissions", f"aws ec2 stop-instances --instance-ids {iid} --region {region} --dry-run"),
            _step(2, "Stop the instance and wait",
                  f"aws ec2 stop-instances --instance-ids {iid} --region {region} && "
                  f"aws ec2 wait instance-stopped --instance-ids {iid} --region {region}"),
            _step(3, f"Change instance type to {target}",
                  f"aws ec2 modify-instance-attribute --instance-id {iid} --instance-type Value={target} --region {region}"),
            _step(4, "Start the instance", f"aws ec2 start-instances --instance-ids {iid} --region {region}"),
        ],
        boto3_code=code,
    )


BUILDERS = {
    "stop_instance": _stop_instance,
    "delete_volume": _delete_volume,
    "snapshot_volume": _snapshot_volume,
    "resize_instance": _resize_instance,
}


def build_plan(finding: Finding) -> RemediationPlan:
    if finding.action_type not in BUILDERS:
        raise RemediationValidationError(f"No remediation template for action {finding.action_type!r}.")
    return BUILDERS[finding.action_type](finding)


def create_remediations(db: Session, run: AnalysisRun, findings: list[Finding]) -> tuple[list[Remediation], list[dict]]:
    created, skipped = [], []
    for finding in findings:
        if not finding.action_type:
            continue
        try:
            plan = build_plan(finding)
        except RemediationValidationError as exc:
            finding.warnings = [*finding.warnings, f"Remediation not generated: {exc}"]
            skipped.append({"finding_id": finding.id, "resource_id": finding.resource_id, "reason": str(exc)})
            continue
        remediation = Remediation(
            finding_id=finding.id, run_id=run.id, resource_id=finding.resource_id, region=finding.region,
            action_type=plan.action_type, title=plan.title, destructive=plan.destructive, disruptive=plan.disruptive,
            purpose=plan.purpose, expected_impact=plan.expected_impact, risks=plan.risks,
            prerequisites=plan.prerequisites, cli_steps=plan.cli_steps, boto3_code=plan.boto3_code, status="pending",
        )
        db.add(remediation)
        created.append(remediation)
    db.flush()
    return created, skipped
