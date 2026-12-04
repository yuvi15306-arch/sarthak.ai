from datetime import UTC, datetime
from decimal import Decimal
import uuid
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ExtractedInvoice(Base):
    """Structured invoice record extracted from a document with source lineage & confidence."""

    __tablename__ = "extracted_invoices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=False)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), unique=True, nullable=False)

    invoice_number: Mapped[str] = mapped_column(String(100), default="", index=True, nullable=False)
    invoice_date: Mapped[str] = mapped_column(String(32), default="", nullable=False)  # ISO YYYY-MM-DD
    due_date: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    supplier_gstin: Mapped[str] = mapped_column(String(20), default="", index=True, nullable=False)
    buyer_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    buyer_gstin: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    place_of_supply: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)

    taxable_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    igst_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    cess_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)

    line_items: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    field_confidences: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    source_references: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    provider_name: Mapped[str] = mapped_column(String(64), default="deterministic-indian-ocr", nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), default="rules-v1", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), default="invoice-schema-v1", nullable=False)
    correction_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    document = relationship("Document", back_populates="extracted_invoice")


class ValidationResult(Base):
    """Deterministic validation rule check output attached to a document."""

    __tablename__ = "validation_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    rule_id: Mapped[str] = mapped_column(String(32), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # pass | warning | fail
    severity: Mapped[str] = mapped_column(String(20), nullable=False)  # low | medium | high
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    document = relationship("Document", back_populates="validation_results")


class LedgerMapping(Base):
    """Firm-specific (and optionally client-specific) vendor-to-ledger mapping rules."""

    __tablename__ = "ledger_mappings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    client_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=True)
    vendor_key: Mapped[str] = mapped_column(String(200), index=True, nullable=False)  # GSTIN or normalized supplier/keyword
    vendor_display_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    suggested_ledger: Mapped[str] = mapped_column(String(160), nullable=False)
    voucher_type: Mapped[str] = mapped_column(String(64), default="Purchase", nullable=False)
    itc_eligible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.95, nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AccountingDraft(Base):
    """Draft double-entry voucher generated from extracted invoice + ledger rule. Never silently posted."""

    __tablename__ = "accounting_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=False)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), unique=True, nullable=False)

    voucher_type: Mapped[str] = mapped_column(String(64), default="Purchase", nullable=False)
    expense_ledger: Mapped[str] = mapped_column(String(160), default="Office & Operating Expenses", nullable=False)
    party_ledger: Mapped[str] = mapped_column(String(160), default="Sundry Creditors", nullable=False)
    narration: Mapped[str] = mapped_column(Text, default="", nullable=False)
    itc_eligible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    lines: Mapped[list] = mapped_column(JSON, default=list, nullable=False)  # [{"ledger","side":"Dr"|"Cr","amount":"100.00"}]
    suggestion_source: Mapped[str] = mapped_column(String(120), default="default_rule", nullable=False)
    suggestion_confidence: Mapped[float] = mapped_column(Float, default=0.75, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)  # draft | approved | rejected | exported
    reviewer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    document = relationship("Document", back_populates="accounting_draft")


class ReconciliationRecord(Base):
    """Normalized rows parsed from uploaded Bank Statements or GSTR-2B CSV files."""

    __tablename__ = "reconciliation_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=False)
    source_document_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)  # bank_statement | gstr_2b
    period: Mapped[str] = mapped_column(String(20), nullable=False)
    txn_date: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_no: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    counterparty_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    counterparty_gstin: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    raw_row: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ReconciliationMatch(Base):
    """Suggested or confirmed reconciliation match between a statement/GST row and an invoice."""

    __tablename__ = "reconciliation_matches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(36), ForeignKey("reconciliation_records.id", ondelete="CASCADE"), nullable=False)
    target_document_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    match_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="unmatched", nullable=False)  # matched | suggested | mismatch | unmatched | rejected
    evidence: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    reviewer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
