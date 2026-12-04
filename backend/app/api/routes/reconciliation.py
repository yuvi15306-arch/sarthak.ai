from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.client import Client
from app.models.document import Document
from app.models.invoice import ExtractedInvoice, ReconciliationMatch, ReconciliationRecord
from app.models.user import User
from app.schemas.reconciliation import (
    ReconciliationDecisionRequest,
    ReconciliationMatchOut,
    ReconciliationRecordOut,
)
from app.services.audit_service import record_audit_event
from app.services.reconciliation_service import run_reconciliation_matching

router = APIRouter(prefix="/api/reconciliation", tags=["reconciliation"])


@router.get("/matches", response_model=list[ReconciliationMatchOut])
def list_reconciliation_matches(
    client_id: str = Query(...),
    source_type: str | None = None,
    period: str | None = None,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[ReconciliationMatchOut]:
    client = db.scalar(
        select(Client).where(Client.id == client_id, Client.firm_id == current_user.firm_id)
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client workspace not found.")

    q = select(ReconciliationMatch).where(
        ReconciliationMatch.firm_id == current_user.firm_id,
        ReconciliationMatch.client_id == client.id,
    )
    if source_type:
        q = q.where(ReconciliationMatch.source_type == source_type)
    matches = db.scalars(q.order_by(ReconciliationMatch.match_score.desc())).all()

    record_ids = [m.source_record_id for m in matches]
    records = {
        r.id: r
        for r in db.scalars(select(ReconciliationRecord).where(ReconciliationRecord.id.in_(record_ids))).all()
    } if record_ids else {}

    target_doc_ids = [m.target_document_id for m in matches if m.target_document_id]
    inv_by_doc = {
        inv.document_id: inv
        for inv in db.scalars(
            select(ExtractedInvoice).where(ExtractedInvoice.document_id.in_(target_doc_ids))
        ).all()
    } if target_doc_ids else {}

    out: list[ReconciliationMatchOut] = []
    for m in matches:
        rec = records.get(m.source_record_id)
        if period and rec and rec.period != period:
            continue
        inv = inv_by_doc.get(m.target_document_id) if m.target_document_id else None
        out.append(
            ReconciliationMatchOut(
                **{
                    "id": m.id,
                    "client_id": m.client_id,
                    "source_record_id": m.source_record_id,
                    "target_document_id": m.target_document_id,
                    "source_type": m.source_type,
                    "match_score": m.match_score,
                    "status": m.status,
                    "evidence": m.evidence,
                    "reviewer_id": m.reviewer_id,
                    "created_at": m.created_at,
                },
                record=ReconciliationRecordOut.model_validate(rec) if rec else None,
                matched_invoice_number=inv.invoice_number if inv else None,
                matched_supplier_name=inv.supplier_name if inv else None,
                matched_invoice_total=inv.total_amount if inv else None,
            )
        )
    return out


@router.post("/run", response_model=dict)
def trigger_reconciliation(
    client_id: str = Query(...),
    source_type: str = Query(..., pattern="^(bank_statement|gstr_2b)$"),
    period: str | None = None,
    current_user: User = Depends(require_permission("run_reconciliation")),
    db: Session = Depends(get_db),
) -> dict:
    client = db.scalar(
        select(Client).where(Client.id == client_id, Client.firm_id == current_user.firm_id)
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client workspace not found.")

    matches = run_reconciliation_matching(
        db,
        firm_id=current_user.firm_id,
        client_id=client.id,
        source_type=source_type,
        period=period,
    )
    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="reconciliation.executed",
        entity_type="client",
        entity_id=client.id,
        metadata={"source_type": source_type, "match_rows": len(matches)},
    )
    db.commit()
    return {"total_rows": len(matches), "matched": sum(1 for m in matches if m.status == "matched")}


@router.patch("/matches/{match_id}", response_model=ReconciliationMatchOut)
def decide_reconciliation_match(
    match_id: str,
    payload: ReconciliationDecisionRequest,
    current_user: User = Depends(require_permission("approve_reject")),
    db: Session = Depends(get_db),
) -> ReconciliationMatchOut:
    match = db.scalar(
        select(ReconciliationMatch).where(
            ReconciliationMatch.id == match_id,
            ReconciliationMatch.firm_id == current_user.firm_id,
        )
    )
    if not match:
        raise HTTPException(status_code=404, detail="Reconciliation match not found.")
    if payload.target_document_id:
        target_doc = db.scalar(
            select(Document).where(
                Document.id == payload.target_document_id,
                Document.firm_id == current_user.firm_id,
            )
        )
        if not target_doc:
            raise HTTPException(status_code=404, detail="Target invoice document not found.")
        match.target_document_id = target_doc.id

    match.status = payload.status
    match.reviewer_id = current_user.id
    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="reconciliation.match_decided",
        entity_type="reconciliation_match",
        entity_id=match.id,
        metadata={"status": payload.status, "target_document_id": match.target_document_id},
    )
    db.commit()
    db.refresh(match)

    rec = db.get(ReconciliationRecord, match.source_record_id)
    inv = (
        db.scalar(select(ExtractedInvoice).where(ExtractedInvoice.document_id == match.target_document_id))
        if match.target_document_id
        else None
    )
    return ReconciliationMatchOut(
        id=match.id,
        client_id=match.client_id,
        source_record_id=match.source_record_id,
        target_document_id=match.target_document_id,
        source_type=match.source_type,
        match_score=match.match_score,
        status=match.status,
        evidence=match.evidence,
        reviewer_id=match.reviewer_id,
        created_at=match.created_at,
        record=ReconciliationRecordOut.model_validate(rec) if rec else None,
        matched_invoice_number=inv.invoice_number if inv else None,
        matched_supplier_name=inv.supplier_name if inv else None,
        matched_invoice_total=inv.total_amount if inv else None,
    )
