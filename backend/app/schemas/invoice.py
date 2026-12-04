from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator


def _to_decimal_2(value: object) -> Decimal:
    if value is None or value == "":
        return Decimal("0.00")
    cleaned = str(value).replace(",", "").replace("₹", "").strip()
    return Decimal(cleaned).quantize(Decimal("0.01"))


class InvoiceLineItem(BaseModel):
    description: str = ""
    hsn_sac: str = ""
    quantity: Decimal = Decimal("1.00")
    rate: Decimal = Decimal("0.00")
    taxable_amount: Decimal = Decimal("0.00")
    gst_rate_pct: Decimal = Decimal("18.00")

    @field_validator("quantity", "rate", "taxable_amount", "gst_rate_pct", mode="before")
    @classmethod
    def coerce_decimal(cls, v: object) -> Decimal:
        return _to_decimal_2(v)


class ExtractedInvoiceSchema(BaseModel):
    """Strict Pydantic schema enforced on every OCR/LLM extraction response."""

    invoice_number: str = ""
    invoice_date: str = ""
    due_date: str = ""
    supplier_name: str = ""
    supplier_gstin: str = ""
    buyer_name: str = ""
    buyer_gstin: str = ""
    place_of_supply: str = ""
    currency: str = "INR"
    taxable_value: Decimal = Decimal("0.00")
    cgst_amount: Decimal = Decimal("0.00")
    sgst_amount: Decimal = Decimal("0.00")
    igst_amount: Decimal = Decimal("0.00")
    cess_amount: Decimal = Decimal("0.00")
    total_amount: Decimal = Decimal("0.00")
    line_items: list[InvoiceLineItem] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    field_confidences: dict[str, float] = Field(default_factory=dict)
    source_references: dict = Field(default_factory=dict)

    @field_validator("taxable_value", "cgst_amount", "sgst_amount", "igst_amount", "cess_amount", "total_amount", mode="before")
    @classmethod
    def coerce_money(cls, v: object) -> Decimal:
        return _to_decimal_2(v)


class ExtractedInvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    invoice_number: str
    invoice_date: str
    due_date: str
    supplier_name: str
    supplier_gstin: str
    buyer_name: str
    buyer_gstin: str
    place_of_supply: str
    currency: str
    taxable_value: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    cess_amount: Decimal
    total_amount: Decimal
    line_items: list[dict]
    confidence: float
    field_confidences: dict
    source_references: dict
    provider_name: str
    model_version: str
    prompt_version: str
    correction_count: int
    updated_at: datetime


class ExtractedInvoiceUpdate(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    supplier_name: str | None = None
    supplier_gstin: str | None = None
    buyer_name: str | None = None
    buyer_gstin: str | None = None
    place_of_supply: str | None = None
    taxable_value: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    cess_amount: Decimal | None = None
    total_amount: Decimal | None = None
    expense_ledger: str | None = None
    voucher_type: str | None = None
    itc_eligible: bool | None = None
    narration: str | None = None
    remember_mapping: bool = False

    @field_validator("taxable_value", "cgst_amount", "sgst_amount", "igst_amount", "cess_amount", "total_amount", mode="before")
    @classmethod
    def coerce_optional_money(cls, v: object) -> Decimal | None:
        if v is None:
            return None
        return _to_decimal_2(v)


class ValidationResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rule_id: str
    rule_name: str
    status: str
    severity: str
    explanation: str
    evidence: dict
    created_at: datetime


class AccountingDraftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    client_id: str
    document_id: str
    voucher_type: str
    expense_ledger: str
    party_ledger: str
    narration: str
    itc_eligible: bool
    lines: list[dict]
    suggestion_source: str
    suggestion_confidence: float
    status: str
    reviewer_id: str | None
    updated_at: datetime


class LedgerMappingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firm_id: str
    client_id: str | None
    vendor_key: str
    vendor_display_name: str
    suggested_ledger: str
    voucher_type: str
    itc_eligible: bool
    confidence: float
    approved_by: str | None
    created_at: datetime


class LedgerMappingCreate(BaseModel):
    client_id: str | None = None
    vendor_key: str = Field(min_length=2, max_length=200)
    vendor_display_name: str = ""
    suggested_ledger: str = Field(min_length=2, max_length=160)
    voucher_type: str = "Purchase"
    itc_eligible: bool = True
