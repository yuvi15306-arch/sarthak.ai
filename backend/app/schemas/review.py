from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.document import DocumentOut
from app.schemas.invoice import AccountingDraftOut, ExtractedInvoiceOut, ValidationResultOut


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    entity_type: str
    entity_id: str
    action: str
    user_id: str
    comments: str
    timestamp: datetime


class ReviewActionRequest(BaseModel):
    action: str = Field(pattern="^(approved|rejected|reupload_requested)$")
    comments: str = ""
    remember_mapping: bool = True


class ReviewQueueItemOut(BaseModel):
    document: DocumentOut
    client_name: str
    extracted_invoice: ExtractedInvoiceOut | None
    accounting_draft: AccountingDraftOut | None
    validation_results: list[ValidationResultOut]
    fail_count: int
    warning_count: int
    risk_score: int
    risk_level: str


class DocumentWorkspaceOut(ReviewQueueItemOut):
    ocr_text: str
    ocr_metadata: dict
    approvals: list[ApprovalOut]
