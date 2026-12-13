"""Ingestion orchestration: read -> normalize/validate -> persist."""
from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ingestion.columns import DATASET_TYPES
from app.ingestion.normalizers import normalize_rows
from app.ingestion.readers import IngestionError, detect_format, read_file
from app.models import BillingRecord, Resource, Upload, UtilizationMetric

MODEL_BY_DATASET = {"billing": BillingRecord, "inventory": Resource, "utilization": UtilizationMetric}


def ingest_file(
    db: Session, dataset_type: str, filename: str, content: bytes, *, is_sample: bool = False
) -> Upload:
    if dataset_type not in DATASET_TYPES:
        raise ValueError(f"Unknown dataset type {dataset_type!r}; expected one of {', '.join(DATASET_TYPES)}")

    upload = Upload(filename=filename[:255], dataset_type=dataset_type, is_sample=is_sample, file_format="unknown")
    try:
        upload.file_format = detect_format(filename, content)
        read = read_file(filename, content)
    except IngestionError as exc:
        upload.status = "failed"
        upload.errors = [str(exc)]
        upload.warnings = []
        upload.column_mapping = {}
        db.add(upload)
        db.commit()
        return upload

    upload.detected_layout = read.layout
    result = normalize_rows(dataset_type, read.rows, read.file_format)
    upload.total_rows = result.total_rows
    upload.accepted_rows = len(result.records)
    upload.rejected_rows = result.rejected_rows
    upload.errors = result.errors
    upload.warnings = result.warnings
    upload.column_mapping = result.column_mapping
    if result.fatal or not result.records:
        upload.status = "failed"
        if not result.fatal and not result.errors:
            upload.errors = ["No valid rows were found."]
    elif result.rejected_rows:
        upload.status = "processed_with_errors"
    else:
        upload.status = "processed"

    db.add(upload)
    db.flush()
    if upload.status != "failed":
        model = MODEL_BY_DATASET[dataset_type]
        db.add_all(model(upload_id=upload.id, **record) for record in result.records)
    db.commit()
    return upload


def delete_upload(db: Session, upload: Upload) -> None:
    model = MODEL_BY_DATASET.get(upload.dataset_type)
    if model is not None:
        db.execute(delete(model).where(model.upload_id == upload.id))
    db.delete(upload)
    db.commit()
