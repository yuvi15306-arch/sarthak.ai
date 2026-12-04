from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firm_id: str
    full_name: str
    email: str
    role: str
    status: str


class FirmSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    registration_number: str
    city: str
    plan: str
    settings: dict


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary
    firm: FirmSummary


class FirmUserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern="^(partner|reviewer|preparer|read_only)$")


class FirmSettingsUpdate(BaseModel):
    confidence_threshold: float | None = Field(default=None, ge=0.5, le=0.99)
    high_value_approval_limit: str | None = None
    default_period: str | None = None
    baseline_minutes_per_invoice: float | None = Field(default=None, gt=0, le=60)
    retention_days: int | None = Field(default=None, ge=30, le=3650)
    created_at: datetime | None = None
