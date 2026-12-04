import mimetypes
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.permissions import require_permission
from app.integrations.storage.local_storage import (
    FileValidationError,
    resolve_firm_file,
    save_firm_file,
    validate_upload,
)
from app.models.client import Client
from app.models.document import Document, ProcessingJob
from app.models.user import User
from app.schemas.document import DocumentOut, DocumentUploadResponse, JobStatusOut
from app.services.audit_service import record_audit_event
from app.services.document_intake import enqueue_or_get_job, process_invoice_document, run_job_sync
from app.services.reconciliation_service import ingest_reconciliation_csv, run_reconciliation_matching

router = APIRouter(prefix="/api", tags=["documents"])


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    client_id: str | None = None,
    period: str | None = None,
    status: str | None = None,
    document_kind: str | None = None,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    q = select(Document).where(Document.firm_id == current_user.firm_id)
    if client_id:
        q = q.where(Document.client_id == client_id)
    if period:
        q = q.where(Document.period == period)
    if status:
        q = q.where(Document.status == status)
    if document_kind:
        q = q.where(Document.document_kind == document_kind)
    docs = db.scalars(q.order_by(Document.created_at.desc())).all()
    return [DocumentOut.model_validate(d) for d in docs]


@router.post("/documents/upload", response_model=DocumentUploadResponse, status_code=201)
async def upload_document(
    background_tasks: BackgroundTasks,
    client_id: str = Form(...),
    period: str = Form("2026-11"),
    document_kind: str = Form("purchase_invoice"),
    run_sync: bool = Form(True),
    file: UploadFile = File(...),
    current_user: User = Depends(require_permission("upload_documents")),
    db: Session = Depends(get_db),
) -> DocumentUploadResponse:
    client = db.scalar(
        select(Client).where(Client.id == client_id, Client.firm_id == current_user.firm_id)
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client workspace not found in your firm.")

    content = await file.read()
    try:
        ext, checksum = validate_upload(file.filename or "", content)
    except FileValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing_same_checksum = db.scalar(
        select(Document).where(
            Document.firm_id == current_user.firm_id,
            Document.client_id == client.id,
            Document.checksum == checksum,
        )
    )

    saved_path = save_firm_file(current_user.firm_id, client.id, file.filename or f"upload{ext}", content)
    mime_type = file.content_type or mimetypes.guess_type(saved_path.name)[0] or "application/octet-stream"

    doc = Document(
        firm_id=current_user.firm_id,
        client_id=client.id,
        uploaded_by=current_user.id,
        original_filename=file.filename or saved_path.name,
        storage_path=str(saved_path),
        file_type=ext,
        mime_type=mime_type,
        file_size_bytes=len(content),
        document_kind=document_kind,
        period=period.strip(),
        status="received",
        checksum=checksum,
    )
    db.add(doc)
    db.flush()

    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="document.uploaded",
        entity_type="document",
        entity_id=doc.id,
        metadata={
            "filename": doc.original_filename,
            "client_id": client.id,
            "period": doc.period,
            "document_kind": doc.document_kind,
            "checksum": checksum,
        },
    )
    db.commit()
    db.refresh(doc)

    # Bank statements & GSTR-2B CSVs route directly into normalized reconciliation tables
    if document_kind in ("bank_statement", "gstr_2b"):
        if ext != ".csv":
            raise HTTPException(status_code=400, detail="Bank statements and GSTR-2B uploads must be CSV files.")
        csv_text = content.decode("utf-8", errors="replace")
        recs = ingest_reconciliation_csv(
            db,
            firm_id=current_user.firm_id,
            client_id=client.id,
            source_document_id=doc.id,
            source_type=document_kind,
            period=doc.period,
            csv_text=csv_text,
        )
        run_reconciliation_matching(
            db, firm_id=current_user.firm_id, client_id=client.id, source_type=document_kind, period=doc.period
        )
        doc.status = "validated"
        db.commit()
        db.refresh(doc)
        return DocumentUploadResponse(
            document=DocumentOut.model_validate(doc),
            job=None,
            duplicate_checksum_detected=bool(existing_same_checksum),
            message=f"Ingested {len(recs)} {document_kind.replace('_', ' ')} rows and ran matching.",
        )

    job, _ = enqueue_or_get_job(
        db,
        firm_id=current_user.firm_id,
        document_id=doc.id,
        idempotency_key=f"doc:{doc.id}:v1",
    )

    if run_sync:
        run_job_sync(SessionLocal, job.id, current_user.id)
        db.refresh(doc)
        db.refresh(job)
    else:
        background_tasks.add_task(run_job_sync, SessionLocal, job.id, current_user.id)

    return DocumentUploadResponse(
        document=DocumentOut.model_validate(doc),
        job=JobStatusOut.model_validate(job),
        duplicate_checksum_detected=bool(existing_same_checksum),
        message="Document uploaded and processed." if run_sync else "Document queued for background processing.",
    )


@router.post("/documents/{document_id}/reprocess", response_model=DocumentOut)
def reprocess_document(
    document_id: str,
    current_user: User = Depends(require_permission("upload_documents")),
    db: Session = Depends(get_db),
) -> DocumentOut:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.firm_id == current_user.firm_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    updated = process_invoice_document(db, document_id=doc.id, actor_user_id=current_user.id)
    return DocumentOut.model_validate(updated)


@router.get("/jobs/{job_id}", response_model=JobStatusOut)
def get_job_status(
    job_id: str,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> JobStatusOut:
    job = db.scalar(
        select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.firm_id == current_user.firm_id)
    )
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    return JobStatusOut.model_validate(job)


@router.get("/documents/{document_id}/file")
def download_source_file(
    document_id: str,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> FileResponse:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.firm_id == current_user.firm_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        path = resolve_firm_file(current_user.firm_id, doc.storage_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path=path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
        content_disposition_type="inline",
    )
