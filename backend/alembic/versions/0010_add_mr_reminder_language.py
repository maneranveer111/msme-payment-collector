"""Allow Marathi (mr) in businesses.reminder_language CHECK constraint.

Revision ID: 0010_add_mr_reminder_language
Revises: 0009_rate_changes_digest_pref
Create Date: 2026-12-27
"""

from alembic import op

revision = "0010_add_mr_reminder_language"
down_revision = "0009_rate_changes_digest_pref"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_businesses_reminder_language", "businesses", type_="check")
    op.create_check_constraint(
        "ck_businesses_reminder_language",
        "businesses",
        "reminder_language IN ('en','hi','gu','mr')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_businesses_reminder_language", "businesses", type_="check")
    op.create_check_constraint(
        "ck_businesses_reminder_language",
        "businesses",
        "reminder_language IN ('en','hi','gu')",
    )
