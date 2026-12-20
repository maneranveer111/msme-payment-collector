"""Bank accounts, statement uploads, statement rows, and statement row decisions

Revision ID: 0006_bank_statements
Revises: 0005_payments_ledger
Create Date: 2026-12-20

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006_bank_statements"
down_revision: str | Sequence[str] | None = "0005_payments_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bank_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("bank_name", sa.Text(), nullable=True),
        sa.Column("account_last4", sa.CHAR(length=4), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "account_last4 IS NULL OR account_last4 ~ '^[0-9]{4}$'",
            name="ck_bank_accounts_last4_digits",
        ),
    )
    op.create_index("ix_bank_accounts_business_id", "bank_accounts", ["business_id"])

    op.create_table(
        "statement_uploads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bank_account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("file_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("period_from", sa.Date(), nullable=True),
        sa.Column("period_to", sa.Date(), nullable=True),
        sa.Column("rows_total", sa.Integer(), nullable=False),
        sa.Column("rows_new", sa.Integer(), nullable=False),
        sa.Column("rows_duplicate", sa.Integer(), nullable=False),
        sa.Column("rows_warning", sa.Integer(), nullable=False),
        sa.Column("mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("file_purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["bank_account_id"], ["bank_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "business_id", "file_sha256", name="uq_statement_uploads_business_sha256"
        ),
    )

    op.create_table(
        "statement_rows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("upload_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bank_account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("row_no", sa.Integer(), nullable=False),
        sa.Column("txn_date", sa.Date(), nullable=False),
        sa.Column("narration", sa.Text(), nullable=False),
        sa.Column("debit", sa.Numeric(14, 2), nullable=False),
        sa.Column("credit", sa.Numeric(14, 2), nullable=False),
        sa.Column("balance", sa.Numeric(14, 2), nullable=True),
        sa.Column("reference", sa.Text(), nullable=True),
        sa.Column(
            "extracted_refs",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("dedupe_key", sa.CHAR(length=64), nullable=False),
        sa.Column("redacted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["upload_id"], ["statement_uploads.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["bank_account_id"], ["bank_accounts.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "business_id",
            "bank_account_id",
            "dedupe_key",
            name="uq_statement_rows_dedupe",
        ),
    )
    op.create_index(
        "ix_statement_rows_upload_id", "statement_rows", ["business_id", "upload_id"]
    )

    op.create_table(
        "statement_row_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("row_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["row_id"], ["statement_rows.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "decision IN ('matched','created_payment','ignored','unignored')",
            name="ck_statement_row_decisions_decision",
        ),
    )
    op.create_index(
        "uq_statement_row_decisions_active_row",
        "statement_row_decisions",
        ["row_id"],
        unique=True,
        postgresql_where=sa.text("decision IN ('matched','created_payment')"),
    )
    op.create_index(
        "uq_statement_row_decisions_active_payment",
        "statement_row_decisions",
        ["payment_id"],
        unique=True,
        postgresql_where=sa.text(
            "payment_id IS NOT NULL AND decision IN ('matched','created_payment')"
        ),
    )

    # Append-only trigger on statement_row_decisions (reuses prevent_append_only_mutation)
    op.execute(
        """
        CREATE TRIGGER trg_statement_row_decisions_immutable
        BEFORE UPDATE OR DELETE ON statement_row_decisions
        FOR EACH ROW
        EXECUTE FUNCTION prevent_append_only_mutation();
        """
    )

    # Restricted trigger on statement_rows: block DELETE, and block UPDATE except redacting
    # unmatched rows (setting narration='[removed]' and redacted_at).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_statement_rows_immutability()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'statement_rows is append-only: DELETE is not allowed';
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.business_id IS DISTINCT FROM OLD.business_id
               OR NEW.upload_id IS DISTINCT FROM OLD.upload_id
               OR NEW.bank_account_id IS DISTINCT FROM OLD.bank_account_id
               OR NEW.row_no IS DISTINCT FROM OLD.row_no
               OR NEW.txn_date IS DISTINCT FROM OLD.txn_date
               OR NEW.debit IS DISTINCT FROM OLD.debit
               OR NEW.credit IS DISTINCT FROM OLD.credit
               OR NEW.balance IS DISTINCT FROM OLD.balance
               OR NEW.reference IS DISTINCT FROM OLD.reference
               OR NEW.extracted_refs IS DISTINCT FROM OLD.extracted_refs
               OR NEW.dedupe_key IS DISTINCT FROM OLD.dedupe_key
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR NEW.narration <> '[removed]'
               OR NEW.redacted_at IS NULL THEN
                RAISE EXCEPTION 'statement_rows only allows redaction of narration and redacted_at';
            END IF;
            IF EXISTS (
                SELECT 1 FROM statement_row_decisions d
                WHERE d.row_id = OLD.id AND d.decision IN ('matched', 'created_payment')
            ) THEN
                RAISE EXCEPTION 'Cannot redact a statement row with a matched decision';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_statement_rows_immutable
        BEFORE UPDATE OR DELETE ON statement_rows
        FOR EACH ROW
        EXECUTE FUNCTION enforce_statement_rows_immutability();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_statement_rows_immutable ON statement_rows;")
    op.execute("DROP FUNCTION IF EXISTS enforce_statement_rows_immutability();")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_statement_row_decisions_immutable ON statement_row_decisions;"
    )

    op.drop_index(
        "uq_statement_row_decisions_active_payment",
        table_name="statement_row_decisions",
    )
    op.drop_index(
        "uq_statement_row_decisions_active_row",
        table_name="statement_row_decisions",
    )
    op.drop_table("statement_row_decisions")

    op.drop_index("ix_statement_rows_upload_id", table_name="statement_rows")
    op.drop_table("statement_rows")
    op.drop_table("statement_uploads")
    op.drop_index("ix_bank_accounts_business_id", table_name="bank_accounts")
    op.drop_table("bank_accounts")
