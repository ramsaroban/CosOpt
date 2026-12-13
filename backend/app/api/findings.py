from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.api.analysis import latest_run
from app.api.serializers import finding_out, findings_out
from app.database import get_db
from app.models import Finding, Remediation
from app.schemas import FindingOut

router = APIRouter(prefix="/api/findings", tags=["findings"])

_RISK_ORDER = case({"high": 0, "medium": 1, "low": 2}, value=Finding.risk_level, else_=3)
_CLASS_ORDER = case({"confirmed": 0, "potential": 1, "insufficient_data": 2, "informational": 3},
                    value=Finding.classification, else_=4)


@router.get("", response_model=list[FindingOut])
def list_findings(
    run_id: int | None = Query(None, description="Defaults to the latest completed run"),
    classification: str | None = None,
    risk_level: str | None = None,
    rule_id: str | None = None,
    resource_id: str | None = None,
    db: Session = Depends(get_db),
) -> list[FindingOut]:
    if run_id is None:
        latest = latest_run(db)
        if latest is None:
            return []
        run_id = latest.id
    query = select(Finding).where(Finding.run_id == run_id)
    if classification:
        query = query.where(Finding.classification == classification)
    if risk_level:
        query = query.where(Finding.risk_level == risk_level)
    if rule_id:
        query = query.where(Finding.rule_id == rule_id)
    if resource_id:
        query = query.where(Finding.resource_id == resource_id)
    query = query.order_by(_CLASS_ORDER, Finding.estimated_monthly_savings.desc().nulls_last(), _RISK_ORDER, Finding.id)
    return findings_out(db, list(db.scalars(query)))


@router.get("/{finding_id}", response_model=FindingOut)
def get_finding(finding_id: int, db: Session = Depends(get_db)) -> FindingOut:
    finding = db.get(Finding, finding_id)
    if finding is None:
        raise HTTPException(404, "Finding not found.")
    rem = db.scalars(select(Remediation).where(Remediation.finding_id == finding_id)).first()
    return finding_out(finding, rem)
