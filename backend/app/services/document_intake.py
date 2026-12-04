from datetime import UTC, datetime
from pathlib import Path
import time
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.document import Document, ProcessingJob
from app.models.firm import Firm
from app.models.invoice import ExtractedInvoice
from app.services.audit_service import record_audit_event
from app.services.extraction_service import extract_invoice_structured
from app.services.ledger_suggestion import suggest_accounting_draft
from app.services.ocr_service import run_ocr
from app.services.validation_service import run_deterministic_validation


def process_invoice_document(db: Session, *, document_id: str, actor_user_id: str) -> Document:
    """Idempotent end-to-end invoice pipeline: OCR -> Extract -> Validate -> Suggest."""
    started = time.perf_counter()
    doc = db.get(Document, document_id)
    if not doc:
        raise ValueError("Document not found.")
    firm = db.get(Firm, doc.firm_id)
    client = db.get(Client, doc.client_id)
    if not firm or not client:
        raise ValueError("Firm or client context missing.")

    doc.status = "extracting"
    db.flush()

    ocr_result = run_ocr(Path(doc.storage_path), doc.file_type)
    doc.ocr_text = ocr_result.full_text
    doc.ocr_metadata = {
        "ocr_engine": ocr_result.ocr_engine,
        "ocr_confidence": ocr_result.ocr_confidence,
        "page_count": len(ocr_result.pages),
        "pages": [{"page_number": p.page_number, "lines": p.lines} for p in ocr_result.pages],
        "image_dimensions": list(ocr_result.image_dimensions) if ocr_result.image_dimensions else None,
        "quality_warnings": ocr_result.quality_warnings or [],
    }

    extraction = extract_invoice_structured(ocr_result, Path(doc.storage_path), doc.mime_type)
    schema = extraction.schema

    inv = db.scalar(select(ExtractedInvoice).where(ExtractedInvoice.document_id == doc.id))
    if not inv:
        inv = ExtractedInvoice(
            firm_id=firm.id,
            client_id=client.id,
            document_id=doc.id,
        )
        db.add(inv)

    inv.invoice_number = schema.invoice_number
    inv.invoice_date = schema.invoice_date
    inv.due_date = schema.due_date
    inv.supplier_name = schema.supplier_name
    inv.supplier_gstin = schema.supplier_gstin
    inv.buyer_name = schema.buyer_name
    inv.buyer_gstin = schema.buyer_gstin
    inv.place_of_supply = schema.place_of_supply
    inv.currency = schema.currency
    inv.taxable_value = schema.taxable_value
    inv.cgst_amount = schema.cgst_amount
    inv.sgst_amount = schema.sgst_amount
    inv.igst_amount = schema.igst_amount
    inv.cess_amount = schema.cess_amount
    inv.total_amount = schema.total_amount
    inv.line_items = [item.model_dump(mode="json") for item in schema.line_items]
    inv.confidence = schema.confidence
    inv.field_confidences = schema.field_confidences
    inv.source_references = schema.source_references
    inv.provider_name = extraction.provider_name
    inv.model_version = extraction.model_version
    inv.prompt_version = extraction.prompt_version
    db.flush()

    validations = run_deterministic_validation(
        db, firm=firm, client=client, document=doc, invoice=inv
    )
    suggest_accounting_draft(db, firm=firm, client=client, document=doc, invoice=inv)

    has_fail_or_warn = any(v.status in ("fail", "warning") for v in validations)
    doc.status = "needs_review" if has_fail_or_warn else "validated"
    doc.processing_ms = int((time.perf_counter() - started) * 1000)

    record_audit_event(
        db,
        firm_id=firm.id,
        user_id=actor_user_id,
        action="document.processed",
        entity_type="document",
        entity_id=doc.id,
        metadata={
            "status": doc.status,
            "provider": extraction.provider_name,
            "model_version": extraction.model_version,
            "confidence": inv.confidence,
            "validation_fails": sum(1 for v in validations if v.status == "fail"),
            "validation_warnings": sum(1 for v in validations if v.status == "warning"),
        },
    )
    db.commit()
    return doc


def enqueue_or_get_job(db: Session, *, firm_id: str, document_id: str, idempotency_key: str) -> tuple[ProcessingJob, bool]:
    """Create an idempotent ProcessingJob or return existing completed/running job."""
    existing = db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == idempotency_key))
    if existing:
        return existing, False
    job = ProcessingJob(
        firm_id=firm_id,
        document_id=document_id,
        idempotency_key=idempotency_key,
        job_type="invoice_pipeline",
        status="queued",
    )
    db.add(job)
    db.commit()
    return job, True


def run_job_sync(db_factory, job_id: str, actor_user_id: str) -> None:
    """Background worker entrypoint executing a queued job safely."""
    db = db_factory()
    try:
        job = db.get(ProcessingJob, job_id)
        if not job or job.status == "completed":
            return
        job.status = "running"
        job.attempts += 1
        db.commit()
        process_invoice_document(db, document_id=job.document_id, actor_user_id=actor_user_id)
        job = db.get(ProcessingJob, job_id)
        if job:
            job.status = "completed"
            job.completed_at = datetime.now(UTC)
            db.commit()
    except Exception as exc:
        job = db.get(ProcessingJob, job_id)
        if job:
            job.status = "failed"
            job.error_message = str(exc)
            db.commit()
    finally:
        db.close()
