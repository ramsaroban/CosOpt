from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine.rules import RULES
from app.engine.runner import ThresholdError, run_analysis
from app.models import AnalysisRun
from app.schemas import AnalysisRequest, AnalysisRunOut, RuleOut

router = APIRouter(prefix="/api", tags=["analysis"])


def latest_run(db: Session) -> AnalysisRun | None:
    return db.scalars(
        select(AnalysisRun).where(AnalysisRun.status == "completed").order_by(AnalysisRun.id.desc()).limit(1)
    ).first()


@router.post("/analysis/run", response_model=AnalysisRunOut, status_code=201)
def run(request: AnalysisRequest = Body(default_factory=AnalysisRequest), db: Session = Depends(get_db)) -> AnalysisRun:
    """Run all optimization rules against currently uploaded data (deterministic, no LLM)."""
    try:
        result = run_analysis(db, request.thresholds)
    except ThresholdError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result.status == "failed":
        raise HTTPException(500, f"Analysis failed: {result.error}")
    return result


@router.get("/analysis/runs", response_model=list[AnalysisRunOut])
def list_runs(db: Session = Depends(get_db)) -> list[AnalysisRun]:
    return list(db.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc())))


@router.get("/analysis/latest", response_model=AnalysisRunOut | None)
def get_latest(db: Session = Depends(get_db)) -> AnalysisRun | None:
    return latest_run(db)


@router.get("/analysis/runs/{run_id}", response_model=AnalysisRunOut)
def get_run(run_id: int, db: Session = Depends(get_db)) -> AnalysisRun:
    result = db.get(AnalysisRun, run_id)
    if result is None:
        raise HTTPException(404, "Analysis run not found.")
    return result


@router.get("/rules", response_model=list[RuleOut])
def list_rules() -> list[RuleOut]:
    return [
        RuleOut(
            rule_id=r.meta.rule_id, name=r.meta.name, description=r.meta.description, category=r.meta.category,
            required_inputs=r.meta.required_inputs, optional_inputs=r.meta.optional_inputs,
            thresholds=r.meta.default_thresholds, threshold_descriptions=r.meta.threshold_descriptions,
            default_risk_level=r.meta.default_risk_level, detection_logic=r.meta.detection_logic,
            savings_method=r.meta.savings_method,
        )
        for r in RULES
    ]
