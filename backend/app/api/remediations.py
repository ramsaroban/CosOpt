from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.analysis import latest_run
from app.api.serializers import remediation_out
from app.database import get_db
from app.models import Finding, Remediation
from app.remediation import simulator
from app.remediation.simulator import WorkflowError
from app.schemas import ApproveRequest, RejectRequest, RemediationOut, SimulationResult

router = APIRouter(prefix="/api/remediations", tags=["remediation"])


def _get(db: Session, remediation_id: int) -> Remediation:
    rem = db.get(Remediation, remediation_id)
    if rem is None:
        raise HTTPException(404, "Remediation not found.")
    return rem


def _out(db: Session, rem: Remediation) -> RemediationOut:
    return remediation_out(rem, db.get(Finding, rem.finding_id))


@router.get("", response_model=list[RemediationOut])
def list_remediations(run_id: int | None = None, status: str | None = None, db: Session = Depends(get_db)):
    if run_id is None:
        latest = latest_run(db)
        if latest is None:
            return []
        run_id = latest.id
    query = select(Remediation).where(Remediation.run_id == run_id)
    if status:
        query = query.where(Remediation.status == status)
    rems = list(db.scalars(query.order_by(Remediation.id)))
    findings = {f.id: f for f in db.scalars(select(Finding).where(Finding.id.in_([r.finding_id for r in rems])))}
    return [remediation_out(r, findings.get(r.finding_id)) for r in rems]


@router.get("/{remediation_id}", response_model=RemediationOut)
def get_remediation(remediation_id: int, db: Session = Depends(get_db)):
    return _out(db, _get(db, remediation_id))


@router.post("/{remediation_id}/approve", response_model=RemediationOut)
def approve(remediation_id: int, body: ApproveRequest = Body(default_factory=ApproveRequest),
            db: Session = Depends(get_db)):
    """Approve a pending remediation. Destructive actions require `acknowledge_destructive: true`."""
    try:
        rem = simulator.approve(db, _get(db, remediation_id), body.reviewer, body.note, body.acknowledge_destructive)
    except WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _out(db, rem)


@router.post("/{remediation_id}/reject", response_model=RemediationOut)
def reject(remediation_id: int, body: RejectRequest = Body(default_factory=RejectRequest),
           db: Session = Depends(get_db)):
    try:
        rem = simulator.reject(db, _get(db, remediation_id), body.reviewer, body.note)
    except WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _out(db, rem)


@router.post("/{remediation_id}/simulate", response_model=SimulationResult)
def simulate(remediation_id: int, db: Session = Depends(get_db)) -> SimulationResult:
    """Simulate execution of an approved remediation. No AWS API is ever called."""
    try:
        rem = simulator.simulate(db, _get(db, remediation_id))
    except WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    return SimulationResult(
        remediation=_out(db, rem),
        message=f"Simulation complete for {rem.resource_id}. No AWS API was called; the resource was not modified.",
    )
