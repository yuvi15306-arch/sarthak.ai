from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import require_permission
from app.integrations.accounting.exporters import (
    export_review_pack_csv,
    export_tally_csv,
    export_tally_xml,
    export_zoho_books_csv,
)
from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.document import Document
from app.models.firm import Firm
from app.models.invoice import AccountingDraft, ExtractedInvoice
from app.models.user import User
from app.schemas.export import AuditEventOut, ExportRequest
from app.services.audit_service import record_audit_event
from app.services.reporting_service import compute_firm_metrics

router = APIRouter(prefix="/api", tags=["exports-metrics-audit"])


@router.post("/exports")
def export_approved_records(
    payload: ExportRequest,
    current_user: User = Depends(require_permission("export_records")),
    db: Session = Depends(get_db),
) -> Response:
    """Export strictly approved (or previously exported) records. Never silently exports unapproved drafts."""
    allowed_statuses = ("approved", "exported")
    if payload.format == "review_pack_csv":
        # Review pack can summarize approved/exported or optionally review items; still scoped to firm
        q = select(Document).where(
            Document.firm_id == current_user.firm_id,
            Document.document_kind.in_(["purchase_invoice", "sales_invoice", "expense_bill"]),
        )
    else:
        q = select(Document).where(
            Document.firm_id == current_user.firm_id,
            Document.status.in_(allowed_statuses),
            Document.document_kind.in_(["purchase_invoice", "sales_invoice", "expense_bill"]),
        )

    if payload.client_id:
        q = q.where(Document.client_id == payload.client_id)
    if payload.period:
        q = q.where(Document.period == payload.period)
    if payload.document_ids:
        q = q.where(Document.id.in_(payload.document_ids))

    docs = db.scalars(q.order_by(Document.created_at)).all()
    if not docs:
        raise HTTPException(
            status_code=400,
            detail="No approved records matched the export filter. Approve drafts in the Review Queue before exporting.",
        )

    items: list[tuple[Document, Client, ExtractedInvoice, AccountingDraft]] = []
    for doc in docs:
        client = db.get(Client, doc.client_id)
        inv = db.scalar(select(ExtractedInvoice).where(ExtractedInvoice.document_id == doc.id))
        draft = db.scalar(select(AccountingDraft).where(AccountingDraft.document_id == doc.id))
        if client and inv and draft:
            items.append((doc, client, inv, draft))

    if not items:
        raise HTTPException(status_code=400, detail="No structured drafts available for export.")

    if payload.format == "tally_csv":
        body = export_tally_csv(items)
        media_type = "text/csv"
        filename = "tally_vouchers_import.csv"
    elif payload.format == "tally_xml":
        body = export_tally_xml(items)
        media_type = "application/xml"
        filename = "tally_vouchers_import.xml"
    elif payload.format == "zoho_csv":
        body = export_zoho_books_csv(items)
        media_type = "text/csv"
        filename = "zoho_books_bills_import.csv"
    else:
        body = export_review_pack_csv(items)
        media_type = "text/csv"
        filename = "monthly_ca_review_pack.csv"

    if payload.format != "review_pack_csv":
        for doc, _client, _inv, draft in items:
            doc.status = "exported"
            draft.status = "exported"

    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="records.exported",
        entity_type="export",
        entity_id=payload.client_id or current_user.firm_id,
        metadata={
            "format": payload.format,
            "count": len(items),
            "document_ids": [d.id for d, *_ in items],
        },
    )
    db.commit()

    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/metrics")
def get_metrics(
    period: str | None = None,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> dict:
    firm = db.get(Firm, current_user.firm_id)
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found.")
    return compute_firm_metrics(db, firm=firm, period=period)


@router.get("/audit-events", response_model=list[AuditEventOut])
def list_audit_events(
    limit: int = 100,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[AuditEventOut]:
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.firm_id == current_user.firm_id)
        .order_by(AuditEvent.timestamp.desc())
        .limit(min(limit, 300))
    ).all()
    users = {
        u.id: u
        for u in db.scalars(select(User).where(User.firm_id == current_user.firm_id)).all()
    }
    out: list[AuditEventOut] = []
    for ev in events:
        u = users.get(ev.user_id)
        out.append(
            AuditEventOut(
                id=ev.id,
                firm_id=ev.firm_id,
                user_id=ev.user_id,
                user_name=u.full_name if u else "System",
                user_role=u.role if u else "",
                action=ev.action,
                entity_type=ev.entity_type,
                entity_id=ev.entity_id,
                timestamp=ev.timestamp,
                event_metadata=ev.event_metadata,
            )
        )
    return out
