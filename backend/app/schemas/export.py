from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ExportRequest(BaseModel):
    client_id: str | None = None
    period: str | None = None
    document_ids: list[str] | None = None
    format: str = Field(default="tally_csv", pattern="^(tally_csv|tally_xml|zoho_csv|review_pack_csv)$")


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firm_id: str
    user_id: str
    user_name: str = ""
    user_role: str = ""
    action: str
    entity_type: str
    entity_id: str
    timestamp: datetime
    event_metadata: dict
