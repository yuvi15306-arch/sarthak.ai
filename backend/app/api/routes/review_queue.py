from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.approval import Approval
from app.models.client import Client
from app.models.document import Document
from app.models.firm import Firm
from app.models.invoice import AccountingDraft, ExtractedInvoice, ValidationResult
from app.models.user import User
from app.schemas.document import DocumentOut
from app.schemas.invoice import (
    AccountingDraftOut,
    ExtractedInvoiceOut,
    ExtractedInvoiceUpdate,
    ValidationResultOut,
)
from app.schemas.review import ApprovalOut, DocumentWorkspaceOut, ReviewActionRequest, ReviewQueueItemOut
from app.services.approval_service import decide_document_review
from app.services.audit_service import record_audit_event
from app.services.ledger_suggestion import learn_firm_mapping, rebuild_draft_lines
from app.services.validation_service import run_deterministic_validation

router = APIRouter(prefix="/api", tags=["review-queue"])


def _compute_risk(doc: Document, inv: ExtractedInvoice | None, validations: list[ValidationResult]) -> tuple[int, str]:
    fails = sum(1 for v in validations if v.status == "fail")
    warns = sum(1 for v in validations if v.status == "warning")
    score = fails * 40 + warns * 15
    if inv and inv.confidence < 0.75:
        score += 20
    if doc.status == "needs_review":
        score += 10
    elif doc.status == "reupload_requested":
        score += 25
    score = min(score, 100)
    level = "high" if score >= 50 else ("medium" if score >= 20 else "low")
    return score, level


def _assemble_queue_item(db: Session, doc: Document, client_name: str) -> ReviewQueueItemOut:
    inv = db.scalar(select(ExtractedInvoice).where(ExtractedInvoice.document_id == doc.id))
    draft = db.scalar(select(AccountingDraft).where(AccountingDraft.document_id == doc.id))
    validations = db.scalars(
        select(ValidationResult).where(ValidationResult.document_id == doc.id).order_by(ValidationResult.rule_id)
    ).all()
    risk_score, risk_level = _compute_risk(doc, inv, list(validations))
    return ReviewQueueItemOut(
        document=DocumentOut.model_validate(doc),
        client_name=client_name,
        extracted_invoice=ExtractedInvoiceOut.model_validate(inv) if inv else None,
        accounting_draft=AccountingDraftOut.model_validate(draft) if draft else None,
        validation_results=[ValidationResultOut.model_validate(v) for v in validations],
        fail_count=sum(1 for v in validations if v.status == "fail"),
        warning_count=sum(1 for v in validations if v.status == "warning"),
        risk_score=risk_score,
        risk_level=risk_level,
    )


@router.get("/review-queue", response_model=list[ReviewQueueItemOut])
def get_review_queue(
    client_id: str | None = None,
    period: str | None = None,
    status: str | None = None,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[ReviewQueueItemOut]:
    q = select(Document).where(
        Document.firm_id == current_user.firm_id,
        Document.document_kind.in_(["purchase_invoice", "sales_invoice", "expense_bill"]),
    )
    if client_id:
        q = q.where(Document.client_id == client_id)
    if period:
        q = q.where(Document.period == period)
    if status and status != "all":
        q = q.where(Document.status == status)
    docs = db.scalars(q.order_by(Document.created_at.desc())).all()

    clients = {
        c.id: c.client_name
        for c in db.scalars(select(Client).where(Client.firm_id == current_user.firm_id)).all()
    }
    items = [_assemble_queue_item(db, d, clients.get(d.client_id, "Unknown Client")) for d in docs]
    items.sort(key=lambda item: (-item.risk_score, item.document.created_at))
    return items


@router.get("/documents/{document_id}/workspace", response_model=DocumentWorkspaceOut)
def get_document_workspace(
    document_id: str,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> DocumentWorkspaceOut:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.firm_id == current_user.firm_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    client = db.get(Client, doc.client_id)
    base_item = _assemble_queue_item(db, doc, client.client_name if client else "Unknown Client")
    approvals = db.scalars(
        select(Approval)
        .where(Approval.entity_id == doc.id, Approval.firm_id == current_user.firm_id)
        .order_by(Approval.timestamp.desc())
    ).all()
    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="document.viewed",
        entity_type="document",
        entity_id=doc.id,
        metadata={"filename": doc.original_filename},
    )
    db.commit()
    return DocumentWorkspaceOut(
        **base_item.model_dump(),
        ocr_text=doc.ocr_text,
        ocr_metadata=doc.ocr_metadata,
        approvals=[ApprovalOut.model_validate(a) for a in approvals],
    )


@router.patch("/documents/{document_id}/invoice", response_model=DocumentWorkspaceOut)
def update_extracted_invoice(
    document_id: str,
    payload: ExtractedInvoiceUpdate,
    current_user: User = Depends(require_permission("edit_extraction")),
    db: Session = Depends(get_db),
) -> DocumentWorkspaceOut:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.firm_id == current_user.firm_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.status == "exported":
        raise HTTPException(status_code=400, detail="Exported records are locked and cannot be modified.")

    firm = db.get(Firm, current_user.firm_id)
    client = db.get(Client, doc.client_id)
    inv = db.scalar(select(ExtractedInvoice).where(ExtractedInvoice.document_id == doc.id))
    draft = db.scalar(select(AccountingDraft).where(AccountingDraft.document_id == doc.id))
    if not firm or not client or not inv:
        raise HTTPException(status_code=404, detail="Extracted invoice record not found.")

    changes: dict[str, dict[str, str]] = {}
    invoice_fields = (
        "invoice_number",
        "invoice_date",
        "due_date",
        "supplier_name",
        "supplier_gstin",
        "buyer_name",
        "buyer_gstin",
        "place_of_supply",
        "taxable_value",
        "cgst_amount",
        "sgst_amount",
        "igst_amount",
        "cess_amount",
        "total_amount",
    )
    for field in invoice_fields:
        new_val = getattr(payload, field)
        if new_val is not None:
            old_val = getattr(inv, field)
            if str(old_val) != str(new_val):
                changes[field] = {"from": str(old_val), "to": str(new_val)}
                setattr(inv, field, new_val)

    if changes:
        inv.correction_count += len(changes)

    if draft:
        if payload.expense_ledger is not None and payload.expense_ledger != draft.expense_ledger:
            changes["expense_ledger"] = {"from": draft.expense_ledger, "to": payload.expense_ledger}
            draft.expense_ledger = payload.expense_ledger
            draft.suggestion_source = "human_corrected"
        if payload.voucher_type is not None and payload.voucher_type != draft.voucher_type:
            changes["voucher_type"] = {"from": draft.voucher_type, "to": payload.voucher_type}
            draft.voucher_type = payload.voucher_type
        if payload.itc_eligible is not None and payload.itc_eligible != draft.itc_eligible:
            changes["itc_eligible"] = {"from": str(draft.itc_eligible), "to": str(payload.itc_eligible)}
            draft.itc_eligible = payload.itc_eligible
        if payload.narration is not None:
            draft.narration = payload.narration
        rebuild_draft_lines(draft, inv)
        if payload.remember_mapping:
            learn_firm_mapping(
                db,
                firm_id=firm.id,
                client_id=client.id,
                invoice=inv,
                suggested_ledger=draft.expense_ledger,
                voucher_type=draft.voucher_type,
                itc_eligible=draft.itc_eligible,
                approved_by=current_user.id,
            )

    db.flush()
    validations = run_deterministic_validation(db, firm=firm, client=client, document=doc, invoice=inv)
    has_issue = any(v.status in ("fail", "warning") for v in validations)
    doc.status = "needs_review" if has_issue else "validated"
    if draft and draft.status == "approved":
        # Editing invalidates previous approval so human re-approves after change
        draft.status = "draft"

    record_audit_event(
        db,
        firm_id=firm.id,
        user_id=current_user.id,
        action="invoice.fields_corrected",
        entity_type="document",
        entity_id=doc.id,
        metadata={"changes": changes, "revalidated_status": doc.status},
    )
    db.commit()
    return get_document_workspace(doc.id, current_user=current_user, db=db)


@router.post("/documents/{document_id}/review", response_model=DocumentWorkspaceOut)
def review_document(
    document_id: str,
    payload: ReviewActionRequest,
    current_user: User = Depends(require_permission("approve_reject")),
    db: Session = Depends(get_db),
) -> DocumentWorkspaceOut:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.firm_id == current_user.firm_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.status == "exported":
        raise HTTPException(status_code=400, detail="Document has already been exported.")

    try:
        decide_document_review(
            db,
            document=doc,
            user=current_user,
            action=payload.action,
            comments=payload.comments,
            remember_mapping=payload.remember_mapping,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return get_document_workspace(doc.id, current_user=current_user, db=db)
