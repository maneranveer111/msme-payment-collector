"""Businesses NOT NULL, interest_rates, invoices, and acceptance tables

Revision ID: 0003_rates_invoices_acceptance
Revises: 0002_auth_tenancy_buyers
Create Date: 2026-12-19

"""
import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003_rates_invoices_acceptance"
down_revision: str | Sequence[str] | None = "0002_auth_tenancy_buyers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Part 1: businesses NOT NULL + confirm udyam_number CHECK
    op.execute(
        "UPDATE businesses SET enterprise_class = 'small' WHERE enterprise_class IS NULL;"
    )
    op.execute(
        "UPDATE businesses SET activity = 'manufacturing' WHERE activity IS NULL;"
    )
    op.alter_column(
        "businesses",
        "enterprise_class",
        existing_type=sa.String(length=32),
        nullable=False,
    )
    op.alter_column(
        "businesses",
        "activity",
        existing_type=sa.String(length=64),
        nullable=False,
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'ck_businesses_udyam_number'
                  AND conrelid = 'businesses'::regclass
            ) THEN
                ALTER TABLE businesses
                ADD CONSTRAINT ck_businesses_udyam_number
                CHECK (
                    udyam_number IS NULL
                    OR udyam_number = ''
                    OR udyam_number ~ '^UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}$'
                );
            END IF;
        END $$;
        """
    )

    # Part 2: interest_rates + seed data
    op.create_table(
        "interest_rates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("bank_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("source", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "verified", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("effective_from", name="uq_interest_rates_effective_from"),
        sa.CheckConstraint("bank_rate > 0", name="ck_interest_rates_bank_rate_pos"),
    )

    interest_rates_table = sa.table(
        "interest_rates",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("effective_from", sa.Date()),
        sa.column("bank_rate", sa.Numeric(5, 2)),
        sa.column("source", sa.Text()),
        sa.column("verified", sa.Boolean()),
    )
    seed_source = "seed from project doc, VERIFY against RBI"
    op.bulk_insert(
        interest_rates_table,
        [
            {
                "id": uuid.uuid4(),
                "effective_from": date(2025, 4, 1),
                "bank_rate": Decimal("6.50"),
                "source": seed_source,
                "verified": False,
            },
            {
                "id": uuid.uuid4(),
                "effective_from": date(2025, 4, 9),
                "bank_rate": Decimal("6.25"),
                "source": seed_source,
                "verified": False,
            },
            {
                "id": uuid.uuid4(),
                "effective_from": date(2025, 6, 6),
                "bank_rate": Decimal("5.75"),
                "source": seed_source,
                "verified": False,
            },
            {
                "id": uuid.uuid4(),
                "effective_from": date(2025, 12, 5),
                "bank_rate": Decimal("5.50"),
                "source": seed_source,
                "verified": False,
            },
            {
                "id": uuid.uuid4(),
                "effective_from": date(2026, 10, 7),
                "bank_rate": Decimal("5.75"),
                "source": seed_source,
                "verified": False,
            },
            {
                "id": uuid.uuid4(),
                "effective_from": date(2026, 12, 4),
                "bank_rate": Decimal("6.25"),
                "source": seed_source,
                "verified": False,
            },
        ],
    )

    # Part 3: composite key on buyers(business_id, id) + invoices table
    op.create_unique_constraint(
        "uq_buyers_business_id_id", "buyers", ["business_id", "id"]
    )

    op.create_table(
        "invoices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("buyer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_number", sa.Text(), nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("financial_year", sa.Text(), nullable=False),
        sa.Column("po_number", sa.Text(), nullable=True),
        sa.Column("po_date", sa.Date(), nullable=True),
        sa.Column("contract_date", sa.Date(), nullable=True),
        sa.Column("supply_date", sa.Date(), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=True),
        sa.Column("activity", sa.Text(), nullable=False),
        sa.Column("taxable_value", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "gst_amount",
            sa.Numeric(14, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "has_written_agreement",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("agreed_days", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("supersedes_invoice_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "eligibility_at_confirmation",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_reason", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["business_id", "buyer_id"],
            ["buyers.business_id", "buyers.id"],
            name="fk_invoices_business_buyer",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_invoice_id"], ["invoices.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "activity IN ('manufacturing', 'services', 'trading')",
            name="ck_invoices_activity",
        ),
        sa.CheckConstraint("taxable_value > 0", name="ck_invoices_taxable_pos"),
        sa.CheckConstraint("gst_amount >= 0", name="ck_invoices_gst_nonneg"),
        sa.CheckConstraint(
            "total_amount = taxable_value + gst_amount",
            name="ck_invoices_total_matches",
        ),
        sa.CheckConstraint(
            "agreed_days IS NULL OR (agreed_days >= 0 AND agreed_days <= 365)",
            name="ck_invoices_agreed_days_range",
        ),
    )
    op.create_index(
        "uq_invoices_active_number_fy",
        "invoices",
        ["business_id", "financial_year", "invoice_number"],
        unique=True,
        postgresql_where=sa.text("cancelled_at IS NULL"),
    )
    op.create_index(
        "ix_invoices_business_buyer", "invoices", ["business_id", "buyer_id"]
    )
    op.create_index(
        "ix_invoices_business_confirmed", "invoices", ["business_id", "confirmed_at"]
    )

    # Part 4: acceptance_events (append-only) + acceptance_tokens
    op.create_table(
        "acceptance_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("buyer_name", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("client_ip", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["invoices.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint(
            "kind IN ('delivery_recorded', 'buyer_confirmed', 'objection_raised', 'objection_removed')",
            name="ck_acceptance_events_kind",
        ),
        sa.CheckConstraint(
            "source IN ('owner', 'buyer_link')",
            name="ck_acceptance_events_source",
        ),
    )
    op.create_index(
        "ix_acceptance_events_business_invoice",
        "acceptance_events",
        ["business_id", "invoice_id"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_acceptance_events_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'acceptance_events is append-only: % is not allowed', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_acceptance_events_immutable
        BEFORE UPDATE OR DELETE ON acceptance_events
        FOR EACH ROW
        EXECUTE FUNCTION prevent_acceptance_events_mutation();
        """
    )

    op.create_table(
        "acceptance_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["invoices.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("token_hash", name="uq_acceptance_tokens_token_hash"),
    )
    op.create_index(
        "ix_acceptance_tokens_business_invoice",
        "acceptance_tokens",
        ["business_id", "invoice_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_acceptance_tokens_business_invoice", table_name="acceptance_tokens")
    op.drop_table("acceptance_tokens")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_acceptance_events_immutable ON acceptance_events;"
    )
    op.execute("DROP FUNCTION IF EXISTS prevent_acceptance_events_mutation();")
    op.drop_index("ix_acceptance_events_business_invoice", table_name="acceptance_events")
    op.drop_table("acceptance_events")

    op.drop_index("ix_invoices_business_confirmed", table_name="invoices")
    op.drop_index("ix_invoices_business_buyer", table_name="invoices")
    op.drop_index("uq_invoices_active_number_fy", table_name="invoices")
    op.drop_table("invoices")
    op.drop_constraint("uq_buyers_business_id_id", "buyers", type_="unique")

    op.drop_table("interest_rates")

    op.alter_column(
        "businesses",
        "activity",
        existing_type=sa.String(length=64),
        nullable=True,
    )
    op.alter_column(
        "businesses",
        "enterprise_class",
        existing_type=sa.String(length=32),
        nullable=True,
    )
