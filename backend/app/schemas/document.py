from datetime import datetime
from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firm_id: str
    client_id: str
    uploaded_by: str
    original_filename: str
    file_type: str
    mime_type: str
    file_size_bytes: int
    document_kind: str
    period: str
    status: str
    checksum: str
    processing_ms: int
    created_at: datetime
    updated_at: datetime


class JobStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    job_type: str
    status: str
    attempts: int
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class DocumentUploadResponse(BaseModel):
    document: DocumentOut
    job: JobStatusOut | None = None
    duplicate_checksum_detected: bool = False
    message: str
