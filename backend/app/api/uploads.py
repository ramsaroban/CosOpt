from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.ingestion import delete_upload, ingest_file
from app.ingestion.columns import DATASET_TYPES
from app.models import Upload
from app.schemas import MessageOut, UploadOut

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


@router.post("/{dataset_type}", response_model=UploadOut, status_code=201)
async def upload_dataset(dataset_type: str, file: UploadFile = File(...), db: Session = Depends(get_db)) -> Upload:
    """Upload a billing, inventory or utilization file (CSV or JSON).

    The response describes validation results. A file that fails validation is still
    recorded (status `failed`) so it appears in upload history with its errors.
    """
    if dataset_type not in DATASET_TYPES:
        raise HTTPException(404, f"Unknown dataset type '{dataset_type}'. Use one of: {', '.join(DATASET_TYPES)}.")
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(413, f"File exceeds the {settings.max_upload_bytes // (1024 * 1024)} MB upload limit.")
    return ingest_file(db, dataset_type, file.filename or "upload", content)


@router.get("", response_model=list[UploadOut])
def list_uploads(db: Session = Depends(get_db)) -> list[Upload]:
    return list(db.scalars(select(Upload).order_by(Upload.uploaded_at.desc(), Upload.id.desc())))


@router.get("/{upload_id}", response_model=UploadOut)
def get_upload(upload_id: int, db: Session = Depends(get_db)) -> Upload:
    upload = db.get(Upload, upload_id)
    if upload is None:
        raise HTTPException(404, "Upload not found.")
    return upload


@router.delete("/{upload_id}", response_model=MessageOut)
def remove_upload(upload_id: int, db: Session = Depends(get_db)) -> MessageOut:
    upload = db.get(Upload, upload_id)
    if upload is None:
        raise HTTPException(404, "Upload not found.")
    delete_upload(db, upload)
    return MessageOut(message=f"Upload {upload_id} and its records were deleted. Re-run the analysis to refresh results.")
