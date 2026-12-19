"""Documents, disputes, and import_batches tables

Revision ID: 0004_documents_disputes_import
Revises: 0003_rates_invoices_acceptance
Create Date: 2026-12-20

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_documents_disputes_import"
down_revision: str | Sequence[str] | None = "0003_rates_invoices_acceptance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # documents
    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column(
            "is_evidence",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["invoices.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("storage_key", name="uq_documents_storage_key"),
        sa.CheckConstraint(
            "kind IN ('invoice_copy','purchase_order','challan','e_way_bill','transport_receipt','buyer_email','payment_proof','cheque_image','cash_receipt','dispute_letter','statement','other')",
            name="ck_documents_kind",
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_documents_size_nonneg"),
    )
    op.create_index(
        "ix_documents_business_invoice",
        "documents",
        ["business_id", "invoice_id"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_documents_immutable_field_update()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NEW.sha256 IS DISTINCT FROM OLD.sha256
               OR NEW.storage_key IS DISTINCT FROM OLD.storage_key
               OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes
               OR NEW.uploaded_at IS DISTINCT FROM OLD.uploaded_at
               OR NEW.business_id IS DISTINCT FROM OLD.business_id
               OR NEW.invoice_id IS DISTINCT FROM OLD.invoice_id THEN
                RAISE EXCEPTION 'documents immutable metadata cannot be modified';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_documents_immutable_metadata
        BEFORE UPDATE ON documents
        FOR EACH ROW
        EXECUTE FUNCTION prevent_documents_immutable_field_update();
        """
    )

    # disputes
    op.create_table(
        "disputes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("opened_on", sa.Date(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("disputed_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            server_default="open",
            nullable=False,
        ),
        sa.Column("resolved_on", sa.Date(), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("acceptance_event_id", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["invoices.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["acceptance_event_id"], ["acceptance_events.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint(
            "source IN ('buyer_objection', 'owner_entered')",
            name="ck_disputes_source",
        ),
        sa.CheckConstraint("disputed_amount > 0", name="ck_disputes_amount_pos"),
        sa.CheckConstraint(
            "status IN ('open', 'resolved')",
            name="ck_disputes_status",
        ),
        sa.CheckConstraint(
            "resolution IS NULL OR resolution IN ('settled', 'credit_note', 'withdrawn', 'escalated')",
            name="ck_disputes_resolution",
        ),
        sa.CheckConstraint(
            "status = 'open' OR (resolved_on IS NOT NULL AND resolution IS NOT NULL)",
            name="ck_disputes_resolved_fields",
        ),
    )
    op.create_index(
        "ix_disputes_business_invoice",
        "disputes",
        ["business_id", "invoice_id"],
    )

    # import_batches
    op.create_table(
        "import_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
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
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("business_id", "sha256", name="uq_import_batches_business_sha256"),
        sa.CheckConstraint("row_count >= 0", name="ck_import_batches_row_count_nonneg"),
    )


def downgrade() -> None:
    op.drop_table("import_batches")
    op.drop_index("ix_disputes_business_invoice", table_name="disputes")
    op.drop_table("disputes")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_documents_immutable_metadata ON documents;"
    )
    op.execute("DROP FUNCTION IF EXISTS prevent_documents_immutable_field_update();")
    op.drop_index("ix_documents_business_invoice", table_name="documents")
    op.drop_table("documents")
