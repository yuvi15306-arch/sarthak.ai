from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.client import Client, MissingDocumentReminder
from app.models.document import Document
from app.models.firm import Firm
from app.models.invoice import (
    AccountingDraft,
    ExtractedInvoice,
    ReconciliationMatch,
    ValidationResult,
)


def compute_firm_metrics(db: Session, *, firm: Firm, period: str | None = None) -> dict:
    """Compute pilot operational & unit metrics scoped strictly to firm_id."""
    doc_q = select(Document).where(
        Document.firm_id == firm.id,
        Document.document_kind.in_(["purchase_invoice", "sales_invoice", "expense_bill"]),
    )
    if period:
        doc_q = doc_q.where(Document.period == period)
    docs = db.scalars(doc_q).all()

    total_docs = len(docs)
    doc_ids = [d.id for d in docs]

    invoices = (
        db.scalars(select(ExtractedInvoice).where(ExtractedInvoice.document_id.in_(doc_ids))).all()
        if doc_ids
        else []
    )
    validations = (
        db.scalars(select(ValidationResult).where(ValidationResult.document_id.in_(doc_ids))).all()
        if doc_ids
        else []
    )

    status_counts: dict[str, int] = {
        "received": 0,
        "extracting": 0,
        "validated": 0,
        "needs_review": 0,
        "reupload_requested": 0,
        "approved": 0,
        "rejected": 0,
        "exported": 0,
    }
    for d in docs:
        status_counts[d.status] = status_counts.get(d.status, 0) + 1

    corrected_invoices = sum(1 for inv in invoices if inv.correction_count > 0)
    field_correction_rate = round((corrected_invoices / len(invoices)) * 100, 1) if invoices else 0.0
    straight_through_rate = (
        round(((len(invoices) - corrected_invoices) / len(invoices)) * 100, 1) if invoices else 0.0
    )

    routed_to_review = sum(
        1 for d in docs if d.status in ("needs_review", "reupload_requested")
    )
    exception_rate = round((routed_to_review / total_docs) * 100, 1) if total_docs else 0.0

    arithmetic_or_dup_caught = sum(
        1
        for v in validations
        if v.status == "fail" and v.rule_id in ("VAL-003", "VAL-004", "VAL-007", "VAL-002")
    )

    proc_times = sorted(d.processing_ms for d in docs if d.processing_ms > 0)
    median_ms = proc_times[len(proc_times) // 2] if proc_times else 0

    baseline_min = float((firm.settings or {}).get("baseline_minutes_per_invoice", 4.5))
    automated_min_per_inv = 0.85
    processed_count = status_counts["validated"] + status_counts["approved"] + status_counts["exported"]
    staff_minutes_saved = round(max(0.0, (baseline_min - automated_min_per_inv) * processed_count), 1)

    total_taxable = sum((Decimal(str(inv.taxable_value)) for inv in invoices), Decimal("0.00"))
    total_gst = sum(
        (
            Decimal(str(inv.cgst_amount)) + Decimal(str(inv.sgst_amount)) + Decimal(str(inv.igst_amount))
            for inv in invoices
        ),
        Decimal("0.00"),
    )
    total_gross = sum((Decimal(str(inv.total_amount)) for inv in invoices), Decimal("0.00"))

    clients = db.scalars(select(Client).where(Client.firm_id == firm.id)).all()
    missing_reminders = db.scalars(
        select(MissingDocumentReminder).where(
            MissingDocumentReminder.firm_id == firm.id,
            MissingDocumentReminder.status != "received",
        )
    ).all()
    recon_matches = db.scalars(
        select(ReconciliationMatch).where(ReconciliationMatch.firm_id == firm.id)
    ).all()

    return {
        "total_documents": total_docs,
        "active_clients": len(clients),
        "status_breakdown": status_counts,
        "median_processing_ms": median_ms,
        "field_correction_rate_pct": field_correction_rate,
        "clean_extraction_rate_pct": straight_through_rate,
        "exception_rate_pct": exception_rate,
        "errors_caught_before_export": arithmetic_or_dup_caught,
        "estimated_staff_minutes_saved": staff_minutes_saved,
        "baseline_minutes_per_invoice": baseline_min,
        "total_taxable_value": str(total_taxable.quantize(Decimal("0.01"))),
        "total_gst_value": str(total_gst.quantize(Decimal("0.01"))),
        "total_invoice_value": str(total_gross.quantize(Decimal("0.01"))),
        "pending_missing_documents": len(missing_reminders),
        "reconciliation_summary": {
            "total": len(recon_matches),
            "matched": sum(1 for m in recon_matches if m.status == "matched"),
            "suggested": sum(1 for m in recon_matches if m.status == "suggested"),
            "mismatch": sum(1 for m in recon_matches if m.status == "mismatch"),
            "unmatched": sum(1 for m in recon_matches if m.status == "unmatched"),
        },
    }
