"""Limitation acknowledgements, write-offs, and claims

Revision ID: 0008_limitation_writeoffs_claims
Revises: 0007_reminders_jobs_email
Create Date: 2026-12-20

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_limitation_writeoffs_claims"
down_revision: str | Sequence[str] | None = "0007_reminders_jobs_email"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # debt_acknowledgements (append-only)
    op.create_table(
        "debt_acknowledgements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("acknowledged_on", sa.Date(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("recorded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "kind IN ('email','letter','signed_statement','part_payment_letter','other')",
            name="ck_debt_acknowledgements_kind",
        ),
        sa.CheckConstraint(
            "note IS NULL OR char_length(note) <= 500",
            name="ck_debt_acknowledgements_note_len",
        ),
    )
    op.create_index(
        "ix_debt_acknowledgements_biz_inv",
        "debt_acknowledgements",
        ["business_id", "invoice_id"],
    )
    op.execute(
        """
        CREATE TRIGGER trg_debt_acknowledgements_immutable
        BEFORE UPDATE OR DELETE ON debt_acknowledgements
        FOR EACH ROW
        EXECUTE FUNCTION prevent_append_only_mutation();
        """
    )

    # invoice_write_offs (append-only)
    op.create_table(
        "invoice_write_offs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("written_off_on", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("recorded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("invoice_id", name="uq_invoice_write_offs_invoice"),
        sa.CheckConstraint("amount > 0", name="ck_invoice_write_offs_amount_pos"),
    )
    op.create_index(
        "ix_invoice_write_offs_biz",
        "invoice_write_offs",
        ["business_id"],
    )
    op.execute(
        """
        CREATE TRIGGER trg_invoice_write_offs_immutable
        BEFORE UPDATE OR DELETE ON invoice_write_offs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_append_only_mutation();
        """
    )

    # claims (immutable snapshot/identity fields + no DELETE)
    op.create_table(
        "claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("buyer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("pack_storage_key", sa.Text(), nullable=True),
        sa.Column("pack_sha256", sa.CHAR(64), nullable=True),
        sa.Column("pack_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("pack_generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("manifest_sha256", sa.CHAR(64), nullable=True),
        sa.Column("generation_error", sa.Text(), nullable=True),
        sa.Column("filed_on", sa.Date(), nullable=True),
        sa.Column("portal_reference", sa.Text(), nullable=True),
        sa.Column("council_name", sa.Text(), nullable=True),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("closed_reason", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "status IN ('draft','generating','ready','failed','filed','closed')",
            name="ck_claims_status",
        ),
        sa.CheckConstraint(
            "closed_reason IS NULL OR closed_reason IN ('settled','withdrawn','award_received','other')",
            name="ck_claims_closed_reason",
        ),
    )
    op.create_index("ix_claims_biz_status", "claims", ["business_id", "status"])
    op.create_index("ix_claims_biz_buyer", "claims", ["business_id", "buyer_id"])
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_claim_immutable_mutation()
        RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'claims rows cannot be deleted';
            END IF;
            IF NEW.business_id IS DISTINCT FROM OLD.business_id
               OR NEW.buyer_id IS DISTINCT FROM OLD.buyer_id
               OR NEW.as_of IS DISTINCT FROM OLD.as_of
               OR NEW.snapshot IS DISTINCT FROM OLD.snapshot
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR NEW.created_by IS DISTINCT FROM OLD.created_by THEN
                RAISE EXCEPTION 'claims immutable fields cannot be updated';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_claims_immutable
        BEFORE UPDATE OR DELETE ON claims
        FOR EACH ROW
        EXECUTE FUNCTION prevent_claim_immutable_mutation();
        """
    )

    # claim_invoices (append-only)
    op.create_table(
        "claim_invoices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("balance_due", sa.Numeric(14, 2), nullable=False),
        sa.Column("interest_unpaid", sa.Numeric(14, 2), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["claim_id"], ["claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("claim_id", "invoice_id", name="uq_claim_invoices_pair"),
    )
    op.create_index("ix_claim_invoices_biz_inv", "claim_invoices", ["business_id", "invoice_id"])
    op.execute(
        """
        CREATE TRIGGER trg_claim_invoices_immutable
        BEFORE UPDATE OR DELETE ON claim_invoices
        FOR EACH ROW
        EXECUTE FUNCTION prevent_append_only_mutation();
        """
    )

    # claim_events (append-only)
    op.create_table(
        "claim_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["claim_id"], ["claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "kind IN ('created','pack_requested','pack_generated','pack_failed','filed','status_update','hearing','settled','withdrawn','award','note')",
            name="ck_claim_events_kind",
        ),
    )
    op.create_index("ix_claim_events_claim", "claim_events", ["claim_id"])
    op.execute(
        """
        CREATE TRIGGER trg_claim_events_immutable
        BEFORE UPDATE OR DELETE ON claim_events
        FOR EACH ROW
        EXECUTE FUNCTION prevent_append_only_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_claim_events_immutable ON claim_events")
    op.drop_table("claim_events")
    op.execute("DROP TRIGGER IF EXISTS trg_claim_invoices_immutable ON claim_invoices")
    op.drop_table("claim_invoices")
    op.execute("DROP TRIGGER IF EXISTS trg_claims_immutable ON claims")
    op.execute("DROP FUNCTION IF EXISTS prevent_claim_immutable_mutation()")
    op.drop_table("claims")
    op.execute("DROP TRIGGER IF EXISTS trg_invoice_write_offs_immutable ON invoice_write_offs")
    op.drop_table("invoice_write_offs")
    op.execute("DROP TRIGGER IF EXISTS trg_debt_acknowledgements_immutable ON debt_acknowledgements")
    op.drop_table("debt_acknowledgements")
