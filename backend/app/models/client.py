from datetime import UTC, datetime
import uuid
from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Client(Base):
    """Business client managed by a CA firm, holding GSTIN and chart-of-accounts settings."""

    __tablename__ = "clients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    pan: Mapped[str | None] = mapped_column(String(10), nullable=True)
    state_code: Mapped[str] = mapped_column(String(2), default="27", nullable=False)
    primary_contact_name: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    primary_contact_email: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    accounting_software: Mapped[str] = mapped_column(String(64), default="TallyPrime", nullable=False)
    accounting_settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    firm = relationship("Firm", back_populates="clients")
    documents = relationship("Document", back_populates="client", cascade="all, delete-orphan")


class MissingDocumentReminder(Base):
    """Tracks expected recurring client documents and generates reviewable follow-up drafts."""

    __tablename__ = "missing_document_reminders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    firm_id: Mapped[str] = mapped_column(String(36), ForeignKey("firms.id", ondelete="CASCADE"), index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=False)
    period: Mapped[str] = mapped_column(String(20), nullable=False)
    expected_item: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="purchase_invoice", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="missing", nullable=False)  # missing | drafted | received
    draft_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
