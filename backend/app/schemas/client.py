from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ClientCreate(BaseModel):
    client_name: str = Field(min_length=2, max_length=200)
    gstin: str | None = Field(default=None, max_length=15)
    pan: str | None = Field(default=None, max_length=10)
    state_code: str = Field(default="27", pattern="^[0-9]{2}$")
    primary_contact_name: str = ""
    primary_contact_email: str = ""
    accounting_software: str = Field(default="TallyPrime", max_length=64)
    accounting_settings: dict = Field(default_factory=dict)


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firm_id: str
    client_name: str
    gstin: str | None
    pan: str | None
    state_code: str
    primary_contact_name: str
    primary_contact_email: str
    accounting_software: str
    accounting_settings: dict
    created_at: datetime


class ClientStatsOut(ClientOut):
    total_documents: int = 0
    needs_review_count: int = 0
    approved_count: int = 0
    exported_count: int = 0
    missing_docs_count: int = 0


class MissingReminderCreate(BaseModel):
    client_id: str
    period: str = Field(min_length=4, max_length=20)
    expected_item: str = Field(min_length=2, max_length=255)
    category: str = "purchase_invoice"


class MissingReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firm_id: str
    client_id: str
    period: str
    expected_item: str
    category: str
    status: str
    draft_message: str
    created_at: datetime
