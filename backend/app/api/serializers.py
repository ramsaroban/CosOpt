from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Finding, Remediation
from app.schemas import FindingOut, RemediationOut


def finding_out(finding: Finding, remediation: Remediation | None) -> FindingOut:
    out = FindingOut.model_validate(finding)
    if remediation is not None:
        out.remediation_id = remediation.id
        out.remediation_status = remediation.status
    return out


def findings_out(db: Session, findings: list[Finding]) -> list[FindingOut]:
    ids = [f.id for f in findings]
    rems = {r.finding_id: r for r in db.scalars(select(Remediation).where(Remediation.finding_id.in_(ids)))} if ids else {}
    return [finding_out(f, rems.get(f.id)) for f in findings]


def remediation_out(rem: Remediation, finding: Finding | None) -> RemediationOut:
    out = RemediationOut.model_validate(rem)
    if finding is not None:
        out.finding_title = finding.title
        out.estimated_monthly_savings = finding.estimated_monthly_savings
        out.risk_level = finding.risk_level
        out.rule_id = finding.rule_id
    return out
