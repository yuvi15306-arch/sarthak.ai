from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field


class ReconciliationRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    client_id: str
    source_type: str
    period: str
    txn_date: str
    reference_no: str
    counterparty_name: str
    counterparty_gstin: str
    amount: Decimal
    tax_amount: Decimal
    created_at: datetime


class ReconciliationMatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    client_id: str
    source_record_id: str
    target_document_id: str | None
    source_type: str
    match_score: float
    status: str
    evidence: dict
    reviewer_id: str | None
    created_at: datetime
    record: ReconciliationRecordOut | None = None
    matched_invoice_number: str | None = None
    matched_supplier_name: str | None = None
    matched_invoice_total: Decimal | None = None


class ReconciliationDecisionRequest(BaseModel):
    status: str = Field(pattern="^(matched|rejected|mismatch)$")
    target_document_id: str | None = None
