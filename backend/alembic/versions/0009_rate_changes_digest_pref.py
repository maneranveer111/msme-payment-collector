"""Interest rate change audit table and user digest preference

Revision ID: 0009_rate_changes_digest_pref
Revises: 0008_limitation_writeoffs_claims
Create Date: 2026-12-24

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_rate_changes_digest_pref"
down_revision: str | Sequence[str] | None = "0008_limitation_writeoffs_claims"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "interest_rate_changes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("rate_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("old_values", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("new_values", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "changed_by",
            sa.Text(),
            server_default=sa.text("'cli'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["rate_id"], ["interest_rates.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "action IN ('add','verify','correct')",
            name="ck_interest_rate_changes_action",
        ),
    )
    op.create_index(
        "ix_interest_rate_changes_rate",
        "interest_rate_changes",
        ["rate_id"],
    )
    op.execute(
        """
        CREATE TRIGGER trg_interest_rate_changes_immutable
        BEFORE UPDATE OR DELETE ON interest_rate_changes
        FOR EACH ROW
        EXECUTE FUNCTION prevent_append_only_mutation();
        """
    )

    op.add_column(
        "users",
        sa.Column(
            "digest_enabled",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "digest_enabled")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_interest_rate_changes_immutable ON interest_rate_changes"
    )
    op.drop_index("ix_interest_rate_changes_rate", table_name="interest_rate_changes")
    op.drop_table("interest_rate_changes")
