"""Auth, refresh tokens, business constraints, and buyers

Revision ID: 0002_auth_tenancy_buyers
Revises: 0001_initial_schema
Create Date: 2026-12-19

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002_auth_tenancy_buyers"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # users: full_name + lowercase email + unique index on lower(email)
    op.add_column(
        "users",
        sa.Column("full_name", sa.Text(), server_default="", nullable=False),
    )
    op.execute("UPDATE users SET email = lower(email) WHERE email <> lower(email);")
    op.create_index(
        "uq_users_email_lower",
        "users",
        [sa.text("lower(email)")],
        unique=True,
    )

    # refresh_tokens
    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])

    # businesses: created_by + CHECK constraints
    op.add_column(
        "businesses",
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_businesses_created_by_users",
        "businesses",
        "users",
        ["created_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_businesses_enterprise_class",
        "businesses",
        "enterprise_class IN ('micro', 'small', 'medium')",
    )
    op.create_check_constraint(
        "ck_businesses_activity",
        "businesses",
        "activity IN ('manufacturing', 'services', 'trading')",
    )
    op.create_check_constraint(
        "ck_businesses_udyam_number",
        "businesses",
        "udyam_number IS NULL OR udyam_number = '' OR udyam_number ~ '^UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}$'",
    )

    # buyers
    op.create_table(
        "buyers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("gstin", sa.Text(), nullable=True),
        sa.Column("ap_email", sa.Text(), nullable=True),
        sa.Column("ap_phone", sa.Text(), nullable=True),
        sa.Column("purchasing_contact_name", sa.Text(), nullable=True),
        sa.Column("purchasing_email", sa.Text(), nullable=True),
        sa.Column("purchasing_phone", sa.Text(), nullable=True),
        sa.Column(
            "relationship_sensitive",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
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
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_buyers_business_id", "buyers", ["business_id"])
    op.create_index(
        "uq_buyers_business_gstin_active",
        "buyers",
        ["business_id", "gstin"],
        unique=True,
        postgresql_where=sa.text("gstin IS NOT NULL AND archived_at IS NULL"),
    )
    op.create_index(
        "ix_buyers_business_name_lower",
        "buyers",
        ["business_id", sa.text("lower(name)")],
    )


def downgrade() -> None:
    op.drop_index("ix_buyers_business_name_lower", table_name="buyers")
    op.drop_index("uq_buyers_business_gstin_active", table_name="buyers")
    op.drop_index("ix_buyers_business_id", table_name="buyers")
    op.drop_table("buyers")

    op.drop_constraint("ck_businesses_udyam_number", "businesses", type_="check")
    op.drop_constraint("ck_businesses_activity", "businesses", type_="check")
    op.drop_constraint("ck_businesses_enterprise_class", "businesses", type_="check")
    op.drop_constraint("fk_businesses_created_by_users", "businesses", type_="foreignkey")
    op.drop_column("businesses", "created_by")

    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")

    op.drop_index("uq_users_email_lower", table_name="users")
    op.drop_column("users", "full_name")
