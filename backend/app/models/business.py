import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Business(Base):
    __tablename__ = "businesses"
    __table_args__ = (
        CheckConstraint(
            "enterprise_class IN ('micro', 'small', 'medium')",
            name="ck_businesses_enterprise_class",
        ),
        CheckConstraint(
            "activity IN ('manufacturing', 'services', 'trading')",
            name="ck_businesses_activity",
        ),
        CheckConstraint(
            "udyam_number IS NULL OR udyam_number = '' OR udyam_number ~ '^UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}$'",
            name="ck_businesses_udyam_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    udyam_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    udyam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    enterprise_class: Mapped[str] = mapped_column(String(32), nullable=False)
    activity: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    contact_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    reminder_language: Mapped[str] = mapped_column(
        Text, server_default="en", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
