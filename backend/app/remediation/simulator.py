"""Approval workflow and simulated execution.

Simulation never imports or calls AWS SDKs. It records what *would* be executed.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Remediation, utcnow

SIMULATION_NOTICE = "SIMULATED - not executed. No AWS API was called and no resource was changed."


class WorkflowError(ValueError):
    """Invalid state transition (maps to HTTP 409)."""


def approve(db: Session, rem: Remediation, reviewer: str, note: str | None, acknowledge_destructive: bool) -> Remediation:
    if rem.status != "pending":
        raise WorkflowError(f"Only pending remediations can be approved (current status: {rem.status}).")
    if rem.destructive and not acknowledge_destructive:
        raise WorkflowError("This remediation is destructive. Set acknowledge_destructive=true to approve it.")
    rem.status = "approved"
    rem.reviewer, rem.review_note, rem.reviewed_at = reviewer, note, utcnow()
    db.commit()
    return rem


def reject(db: Session, rem: Remediation, reviewer: str, note: str | None) -> Remediation:
    if rem.status != "pending":
        raise WorkflowError(f"Only pending remediations can be rejected (current status: {rem.status}).")
    rem.status = "rejected"
    rem.reviewer, rem.review_note, rem.reviewed_at = reviewer, note, utcnow()
    db.commit()
    return rem


def simulate(db: Session, rem: Remediation) -> Remediation:
    if rem.status != "approved":
        raise WorkflowError(f"Only approved remediations can be simulated (current status: {rem.status}).")
    now = utcnow()
    log = [
        {
            "step": step["step"],
            "description": step["description"],
            "command": step["command"],
            "destructive": step["destructive"],
            "result": SIMULATION_NOTICE,
            "would_affect": f"{rem.resource_id} ({rem.region})",
        }
        for step in rem.cli_steps
    ]
    log.append({
        "step": len(log) + 1,
        "description": "Simulation summary",
        "command": None,
        "destructive": False,
        "result": f"Simulation completed at {now:%Y-%m-%d %H:%M:%S} UTC. Resource {rem.resource_id} was NOT modified.",
        "would_affect": None,
    })
    rem.status = "simulated"
    rem.simulated_at = now
    rem.simulation_log = log
    db.commit()
    return rem
