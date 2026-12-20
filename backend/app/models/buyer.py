import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Buyer(Base):
    __tablename__ = "buyers"
    __table_args__ = (
        Index(
            "uq_buyers_business_gstin_active",
            "business_id",
            "gstin",
            unique=True,
            postgresql_where=text("gstin IS NOT NULL AND archived_at IS NULL"),
        ),
        Index(
            "ix_buyers_business_name_lower",
            "business_id",
            text("lower(name)"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    gstin: Mapped[str | None] = mapped_column(Text, nullable=True)
    ap_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    ap_phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    purchasing_contact_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    purchasing_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    purchasing_phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    relationship_sensitive: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    buyer_type: Mapped[str] = mapped_column(
        Text, server_default="unknown", nullable=False
    )
    reminders_opted_out: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    opted_out_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
