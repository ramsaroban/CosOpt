from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.engine.runner import run_analysis
from app.ingestion import ingest_file
from app.models import AnalysisRun, BillingRecord, Finding, Remediation, Resource, Upload, UtilizationMetric
from app.schemas import MessageOut

router = APIRouter(prefix="/api", tags=["demo & data"])

SAMPLE_MANIFEST: list[tuple[str, str]] = [
    ("billing", "billing/aws_cur_billing_2026-09_to_2026-11.csv"),
    ("inventory", "inventory/ec2_describe_instances.json"),
    ("inventory", "inventory/ebs_volumes_inventory.csv"),
    ("utilization", "utilization/ec2_utilization_daily.csv"),
]


def reset_all(db: Session) -> None:
    for model in (Remediation, Finding, AnalysisRun, BillingRecord, Resource, UtilizationMetric, Upload):
        db.execute(delete(model))
    db.commit()


@router.post("/demo/load")
def load_sample_data(run: bool = Query(True, description="Run the analysis after loading"),
                     db: Session = Depends(get_db)) -> dict:
    """Replace all data with the bundled SYNTHETIC sample datasets (and optionally analyse them)."""
    missing = [p for _, p in SAMPLE_MANIFEST if not (settings.sample_data_dir / p).is_file()]
    if missing:
        raise HTTPException(500, f"Sample files not found: {', '.join(missing)}")
    reset_all(db)
    uploads = []
    for dataset_type, rel_path in SAMPLE_MANIFEST:
        path = settings.sample_data_dir / rel_path
        upload = ingest_file(db, dataset_type, f"[SAMPLE] {path.name}", path.read_bytes(), is_sample=True)
        uploads.append({"id": upload.id, "filename": upload.filename, "status": upload.status,
                        "accepted_rows": upload.accepted_rows})
    result = {"message": "Synthetic sample data loaded.", "uploads": uploads, "analysis_run_id": None}
    if run:
        analysis = run_analysis(db)
        result["analysis_run_id"] = analysis.id
        result["message"] = "Synthetic sample data loaded and analysed."
    return result


@router.post("/data/reset", response_model=MessageOut)
def reset_data(db: Session = Depends(get_db)) -> MessageOut:
    """Delete all uploads, records, analysis runs, findings and remediations."""
    reset_all(db)
    return MessageOut(message="All data deleted.")
