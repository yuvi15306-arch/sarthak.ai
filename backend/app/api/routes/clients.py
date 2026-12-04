from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.client import Client, MissingDocumentReminder
from app.models.document import Document
from app.models.invoice import LedgerMapping
from app.models.user import User
from app.schemas.client import (
    ClientCreate,
    ClientOut,
    ClientStatsOut,
    MissingReminderCreate,
    MissingReminderOut,
)
from app.schemas.invoice import LedgerMappingCreate, LedgerMappingOut
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/api", tags=["clients-and-rules"])


@router.get("/clients", response_model=list[ClientStatsOut])
def list_clients(
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[ClientStatsOut]:
    clients = db.scalars(
        select(Client).where(Client.firm_id == current_user.firm_id).order_by(Client.client_name)
    ).all()
    docs = db.scalars(
        select(Document).where(
            Document.firm_id == current_user.firm_id,
            Document.document_kind.in_(["purchase_invoice", "sales_invoice", "expense_bill"]),
        )
    ).all()
    reminders = db.scalars(
        select(MissingDocumentReminder).where(
            MissingDocumentReminder.firm_id == current_user.firm_id,
            MissingDocumentReminder.status != "received",
        )
    ).all()

    out: list[ClientStatsOut] = []
    for c in clients:
        c_docs = [d for d in docs if d.client_id == c.id]
        c_missing = [r for r in reminders if r.client_id == c.id]
        out.append(
            ClientStatsOut(
                **ClientOut.model_validate(c).model_dump(),
                total_documents=len(c_docs),
                needs_review_count=sum(1 for d in c_docs if d.status in ("needs_review", "reupload_requested")),
                approved_count=sum(1 for d in c_docs if d.status == "approved"),
                exported_count=sum(1 for d in c_docs if d.status == "exported"),
                missing_docs_count=len(c_missing),
            )
        )
    return out


@router.post("/clients", response_model=ClientOut, status_code=201)
def create_client(
    payload: ClientCreate,
    current_user: User = Depends(require_permission("create_client")),
    db: Session = Depends(get_db),
) -> ClientOut:
    gstin = payload.gstin.strip().upper() if payload.gstin else None
    client = Client(
        firm_id=current_user.firm_id,
        client_name=payload.client_name.strip(),
        gstin=gstin,
        pan=(payload.pan.strip().upper() if payload.pan else (gstin[2:12] if gstin and len(gstin) >= 12 else None)),
        state_code=gstin[:2] if gstin and len(gstin) >= 2 else payload.state_code,
        primary_contact_name=payload.primary_contact_name.strip(),
        primary_contact_email=payload.primary_contact_email.strip(),
        accounting_software=payload.accounting_software.strip(),
        accounting_settings=payload.accounting_settings,
    )
    db.add(client)
    db.flush()
    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="client.created",
        entity_type="client",
        entity_id=client.id,
        metadata={"client_name": client.client_name, "gstin": client.gstin},
    )
    db.commit()
    db.refresh(client)
    return ClientOut.model_validate(client)


@router.get("/clients/{client_id}", response_model=ClientOut)
def get_client(
    client_id: str,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> ClientOut:
    client = db.scalar(select(Client).where(Client.id == client_id, Client.firm_id == current_user.firm_id))
    if not client:
        raise HTTPException(status_code=404, detail="Client workspace not found.")
    return ClientOut.model_validate(client)


@router.get("/missing-reminders", response_model=list[MissingReminderOut])
def list_missing_reminders(
    client_id: str | None = None,
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[MissingReminderOut]:
    q = select(MissingDocumentReminder).where(MissingDocumentReminder.firm_id == current_user.firm_id)
    if client_id:
        q = q.where(MissingDocumentReminder.client_id == client_id)
    items = db.scalars(q.order_by(MissingDocumentReminder.created_at.desc())).all()
    return [MissingReminderOut.model_validate(i) for i in items]


@router.post("/missing-reminders", response_model=MissingReminderOut, status_code=201)
def create_missing_reminder(
    payload: MissingReminderCreate,
    current_user: User = Depends(require_permission("upload_documents")),
    db: Session = Depends(get_db),
) -> MissingReminderOut:
    client = db.scalar(
        select(Client).where(Client.id == payload.client_id, Client.firm_id == current_user.firm_id)
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client workspace not found.")

    greeting = f"Dear {client.primary_contact_name or client.client_name} team,"
    draft_msg = (
        f"{greeting}\n\n"
        f"For period {payload.period} bookkeeping & GST preparation, we are awaiting: "
        f"{payload.expected_item} ({payload.category.replace('_', ' ')}).\n"
        f"Please share the PDF/scan via your firm intake portal at your earliest convenience so we can complete review.\n\n"
        f"Regards,\nAccounts Review Desk"
    )
    rem = MissingDocumentReminder(
        firm_id=current_user.firm_id,
        client_id=client.id,
        period=payload.period,
        expected_item=payload.expected_item.strip(),
        category=payload.category,
        status="drafted",
        draft_message=draft_msg,
    )
    db.add(rem)
    db.flush()
    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="client.reminder_drafted",
        entity_type="missing_document_reminder",
        entity_id=rem.id,
        metadata={"client_id": client.id, "expected_item": rem.expected_item},
    )
    db.commit()
    db.refresh(rem)
    return MissingReminderOut.model_validate(rem)


@router.patch("/missing-reminders/{reminder_id}/resolve", response_model=MissingReminderOut)
def resolve_missing_reminder(
    reminder_id: str,
    current_user: User = Depends(require_permission("upload_documents")),
    db: Session = Depends(get_db),
) -> MissingReminderOut:
    rem = db.scalar(
        select(MissingDocumentReminder).where(
            MissingDocumentReminder.id == reminder_id,
            MissingDocumentReminder.firm_id == current_user.firm_id,
        )
    )
    if not rem:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    rem.status = "received"
    db.commit()
    db.refresh(rem)
    return MissingReminderOut.model_validate(rem)


@router.get("/ledger-mappings", response_model=list[LedgerMappingOut])
def list_ledger_mappings(
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[LedgerMappingOut]:
    rows = db.scalars(
        select(LedgerMapping).where(LedgerMapping.firm_id == current_user.firm_id).order_by(LedgerMapping.created_at.desc())
    ).all()
    return [LedgerMappingOut.model_validate(r) for r in rows]


@router.post("/ledger-mappings", response_model=LedgerMappingOut, status_code=201)
def create_ledger_mapping(
    payload: LedgerMappingCreate,
    current_user: User = Depends(require_permission("manage_rules")),
    db: Session = Depends(get_db),
) -> LedgerMappingOut:
    if payload.client_id:
        client = db.scalar(
            select(Client).where(Client.id == payload.client_id, Client.firm_id == current_user.firm_id)
        )
        if not client:
            raise HTTPException(status_code=404, detail="Client not found in firm.")
    mapping = LedgerMapping(
        firm_id=current_user.firm_id,
        client_id=payload.client_id,
        vendor_key=payload.vendor_key.strip(),
        vendor_display_name=payload.vendor_display_name.strip() or payload.vendor_key.strip(),
        suggested_ledger=payload.suggested_ledger.strip(),
        voucher_type=payload.voucher_type,
        itc_eligible=payload.itc_eligible,
        confidence=0.98,
        approved_by=current_user.id,
    )
    db.add(mapping)
    db.flush()
    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="rules.ledger_mapping_created",
        entity_type="ledger_mapping",
        entity_id=mapping.id,
        metadata={"vendor_key": mapping.vendor_key, "suggested_ledger": mapping.suggested_ledger},
    )
    db.commit()
    db.refresh(mapping)
    return LedgerMappingOut.model_validate(mapping)
