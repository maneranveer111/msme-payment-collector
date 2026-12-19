import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "buyer_id"],
            ["buyers.business_id", "buyers.id"],
            name="fk_invoices_business_buyer",
        ),
        CheckConstraint(
            "activity IN ('manufacturing', 'services', 'trading')",
            name="ck_invoices_activity",
        ),
        CheckConstraint("taxable_value > 0", name="ck_invoices_taxable_pos"),
        CheckConstraint("gst_amount >= 0", name="ck_invoices_gst_nonneg"),
        CheckConstraint(
            "total_amount = taxable_value + gst_amount",
            name="ck_invoices_total_matches",
        ),
        CheckConstraint(
            "agreed_days IS NULL OR (agreed_days >= 0 AND agreed_days <= 365)",
            name="ck_invoices_agreed_days_range",
        ),
        Index(
            "uq_invoices_active_number_fy",
            "business_id",
            "financial_year",
            "invoice_number",
            unique=True,
            postgresql_where=text("cancelled_at IS NULL"),
        ),
        Index("ix_invoices_business_buyer", "business_id", "buyer_id"),
        Index("ix_invoices_business_confirmed", "business_id", "confirmed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    buyer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("buyers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    invoice_number: Mapped[str] = mapped_column(Text, nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    financial_year: Mapped[str] = mapped_column(Text, nullable=False)
    po_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    po_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    supply_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    activity: Mapped[str] = mapped_column(Text, nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    gst_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    has_written_agreement: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    agreed_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    supersedes_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    eligibility_at_confirmation: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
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
