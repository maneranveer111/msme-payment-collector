"""Payments, payment_events, payment_allocations, adjustments, adjustment_voids (append-only)

Revision ID: 0005_payments_ledger
Revises: 0004_documents_disputes_import
Create Date: 2026-12-20

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005_payments_ledger"
down_revision: str | Sequence[str] | None = "0004_documents_disputes_import"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_APPEND_ONLY_TABLES = (
    "payments",
    "payment_events",
    "payment_allocations",
    "adjustments",
    "adjustment_voids",
)


def upgrade() -> None:
    # payments
    op.create_table(
        "payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("buyer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("received_on", sa.Date(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=True),
        sa.Column("cheque_number", sa.Text(), nullable=True),
        sa.Column("cheque_date", sa.Date(), nullable=True),
        sa.Column("bank_name", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["business_id", "buyer_id"],
            ["buyers.business_id", "buyers.id"],
            name="fk_payments_business_buyer",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "mode IN ('cash','cheque','upi','neft_rtgs','other')",
            name="ck_payments_mode",
        ),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount_pos"),
        sa.CheckConstraint(
            "mode <> 'cheque' OR (cheque_number IS NOT NULL AND cheque_number <> '')",
            name="ck_payments_cheque_number",
        ),
    )
    op.create_index("ix_payments_business_buyer", "payments", ["business_id", "buyer_id"])
    op.create_index(
        "uq_payments_business_idempotency_key",
        "payments",
        ["business_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # payment_events
    op.create_table(
        "payment_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("method", sa.Text(), nullable=True),
        sa.Column("reference", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "kind IN ('deposited','cleared','bounced','verified','reversed')",
            name="ck_payment_events_kind",
        ),
    )
    op.create_index(
        "ix_payment_events_business_payment",
        "payment_events",
        ["business_id", "payment_id"],
    )

    # payment_allocations
    op.create_table(
        "payment_allocations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint("amount <> 0", name="ck_payment_allocations_nonzero"),
    )
    op.create_index(
        "ix_payment_allocations_business_payment",
        "payment_allocations",
        ["business_id", "payment_id"],
    )
    op.create_index(
        "ix_payment_allocations_business_invoice",
        "payment_allocations",
        ["business_id", "invoice_id"],
    )

    # adjustments
    op.create_table(
        "adjustments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "kind IN ('tds','discount','credit_note','return','interest_waiver')",
            name="ck_adjustments_kind",
        ),
        sa.CheckConstraint("amount > 0", name="ck_adjustments_amount_pos"),
    )
    op.create_index(
        "ix_adjustments_business_invoice",
        "adjustments",
        ["business_id", "invoice_id"],
    )

    # adjustment_voids
    op.create_table(
        "adjustment_voids",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("adjustment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("voided_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["adjustment_id"], ["adjustments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["voided_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("adjustment_id", name="uq_adjustment_voids_adjustment_id"),
    )

    # Shared append-only trigger function blocking UPDATE and DELETE
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_append_only_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in _APPEND_ONLY_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW
            EXECUTE FUNCTION prevent_append_only_mutation();
            """
        )


def downgrade() -> None:
    for table in reversed(_APPEND_ONLY_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_immutable ON {table};")
    op.execute("DROP FUNCTION IF EXISTS prevent_append_only_mutation();")

    op.drop_table("adjustment_voids")
    op.drop_index("ix_adjustments_business_invoice", table_name="adjustments")
    op.drop_table("adjustments")
    op.drop_index("ix_payment_allocations_business_invoice", table_name="payment_allocations")
    op.drop_index("ix_payment_allocations_business_payment", table_name="payment_allocations")
    op.drop_table("payment_allocations")
    op.drop_index("ix_payment_events_business_payment", table_name="payment_events")
    op.drop_table("payment_events")
    op.drop_index("uq_payments_business_idempotency_key", table_name="payments")
    op.drop_index("ix_payments_business_buyer", table_name="payments")
    op.drop_table("payments")
