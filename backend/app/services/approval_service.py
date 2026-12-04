from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.approval import Approval
from app.models.document import Document
from app.models.invoice import AccountingDraft, ExtractedInvoice, ValidationResult
from app.models.user import User
from app.services.audit_service import record_audit_event
from app.services.ledger_suggestion import learn_firm_mapping


def decide_document_review(
    db: Session,
    *,
    document: Document,
    user: User,
    action: str,
    comments: str,
    remember_mapping: bool,
) -> Approval:
    """Apply human review decision (approved | rejected | reupload_requested) with audit logging."""
    draft = db.scalar(select(AccountingDraft).where(AccountingDraft.document_id == document.id))
    invoice = db.scalar(select(ExtractedInvoice).where(ExtractedInvoice.document_id == document.id))

    if action == "approved":
        fails = db.scalars(
            select(ValidationResult).where(
                ValidationResult.document_id == document.id,
                ValidationResult.status == "fail",
            )
        ).all()
        if fails and not comments.strip():
            raise ValueError(
                "Document has failing validation checks; provide an override justification in comments before approving."
            )
        document.status = "approved"
        if draft:
            draft.status = "approved"
            draft.reviewer_id = user.id
            if remember_mapping and invoice:
                learn_firm_mapping(
                    db,
                    firm_id=document.firm_id,
                    client_id=document.client_id,
                    invoice=invoice,
                    suggested_ledger=draft.expense_ledger,
                    voucher_type=draft.voucher_type,
                    itc_eligible=draft.itc_eligible,
                    approved_by=user.id,
                )
    elif action == "reupload_requested":
        if not comments.strip():
            raise ValueError("Please specify why a re-upload is requested.")
        document.status = "reupload_requested"
        if draft:
            draft.status = "draft"
            draft.reviewer_id = user.id
    elif action == "rejected":
        if not comments.strip():
            raise ValueError("Please provide a rejection reason for the audit log.")
        document.status = "rejected"
        if draft:
            draft.status = "rejected"
            draft.reviewer_id = user.id
    else:
        raise ValueError(f"Unsupported review action '{action}'.")

    approval = Approval(
        firm_id=document.firm_id,
        entity_type="document",
        entity_id=document.id,
        action=action,
        user_id=user.id,
        comments=comments.strip(),
    )
    db.add(approval)

    record_audit_event(
        db,
        firm_id=document.firm_id,
        user_id=user.id,
        action=f"document.{action}",
        entity_type="document",
        entity_id=document.id,
        metadata={
            "comments": comments.strip(),
            "invoice_number": invoice.invoice_number if invoice else "",
            "remember_mapping": remember_mapping,
        },
    )
    db.commit()
    return approval
