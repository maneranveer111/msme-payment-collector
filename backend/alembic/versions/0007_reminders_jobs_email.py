"""Reminders, reminder_events, promises, jobs, scheduler_state, notifications, email_outbox_log

Revision ID: 0007_reminders_jobs_email
Revises: 0006_bank_statements
Create Date: 2026-12-20

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0007_reminders_jobs_email"
down_revision: str | Sequence[str] | None = "0006_bank_statements"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # buyers: buyer_type, reminders_opted_out, opted_out_at
    op.add_column(
        "buyers",
        sa.Column("buyer_type", sa.Text(), server_default="unknown", nullable=False),
    )
    op.create_check_constraint(
        "ck_buyers_buyer_type",
        "buyers",
        "buyer_type IN ('company','llp','partnership','proprietorship','other','unknown')",
    )
    op.add_column(
        "buyers",
        sa.Column(
            "reminders_opted_out",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "buyers",
        sa.Column("opted_out_at", sa.DateTime(timezone=True), nullable=True),
    )

    # businesses: contact_email, contact_phone, reminder_language
    op.add_column("businesses", sa.Column("contact_email", sa.Text(), nullable=True))
    op.add_column("businesses", sa.Column("contact_phone", sa.Text(), nullable=True))
    op.add_column(
        "businesses",
        sa.Column("reminder_language", sa.Text(), server_default="en", nullable=False),
    )
    op.create_check_constraint(
        "ck_businesses_reminder_language",
        "businesses",
        "reminder_language IN ('en','hi','gu')",
    )

    # promises
    op.create_table(
        "promises",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("buyer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("promised_on", sa.Date(), nullable=False),
        sa.Column("promised_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("balance_at_promise", sa.Numeric(14, 2), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("recorded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "promised_amount IS NULL OR promised_amount > 0",
            name="ck_promises_amount_pos",
        ),
        sa.CheckConstraint(
            "source IN ('phone','whatsapp','email','in_person','other')",
            name="ck_promises_source",
        ),
    )
    op.create_index("ix_promises_business_invoice", "promises", ["business_id", "invoice_id"])

    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_promises_immutability()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'promises is append-only: DELETE is not allowed';
            END IF;
            IF OLD.cancelled_at IS NOT NULL THEN
                RAISE EXCEPTION 'promise is already cancelled and immutable';
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.business_id IS DISTINCT FROM OLD.business_id
               OR NEW.invoice_id IS DISTINCT FROM OLD.invoice_id
               OR NEW.buyer_id IS DISTINCT FROM OLD.buyer_id
               OR NEW.promised_on IS DISTINCT FROM OLD.promised_on
               OR NEW.promised_amount IS DISTINCT FROM OLD.promised_amount
               OR NEW.balance_at_promise IS DISTINCT FROM OLD.balance_at_promise
               OR NEW.source IS DISTINCT FROM OLD.source
               OR NEW.note IS DISTINCT FROM OLD.note
               OR NEW.recorded_by IS DISTINCT FROM OLD.recorded_by
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR NEW.cancelled_at IS NULL THEN
                RAISE EXCEPTION 'promises only allows setting cancelled_at/cancelled_reason once';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_promises_immutable
        BEFORE UPDATE OR DELETE ON promises
        FOR EACH ROW
        EXECUTE FUNCTION enforce_promises_immutability();
        """
    )

    # reminders
    op.create_table(
        "reminders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("buyer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("tone", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=True),
        sa.Column("amount_due", sa.Numeric(14, 2), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("promise_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recipient", sa.Text(), nullable=True),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("owner_confirmed_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("proof_document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("send_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("provider_message_id", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["promise_id"], ["promises.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["proof_document_id"], ["documents.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint("channel IN ('email','whatsapp')", name="ck_reminders_channel"),
        sa.CheckConstraint(
            "status IN ('draft','approved','sending','sent','failed','cancelled')",
            name="ck_reminders_status",
        ),
    )
    op.create_index("ix_reminders_business_invoice", "reminders", ["business_id", "invoice_id"])
    op.execute(
        """
        CREATE UNIQUE INDEX uq_reminders_active_step
        ON reminders (
            business_id,
            invoice_id,
            step,
            channel,
            coalesce(promise_id, '00000000-0000-0000-0000-000000000000'::uuid)
        )
        WHERE status <> 'cancelled' AND step <> 'MANUAL';
        """
    )

    # reminder_events (append-only)
    op.create_table(
        "reminder_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reminder_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reminder_id"], ["reminders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "kind IN ('generated','edited','approved','send_attempt','sent','failed','owner_confirmed_sent','cancelled','regenerated')",
            name="ck_reminder_events_kind",
        ),
    )
    op.execute(
        """
        CREATE TRIGGER trg_reminder_events_immutable
        BEFORE UPDATE OR DELETE ON reminder_events
        FOR EACH ROW
        EXECUTE FUNCTION prevent_append_only_mutation();
        """
    )

    # jobs
    op.create_table(
        "jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("dedupe_key", sa.Text(), nullable=True),
        sa.Column(
            "run_after",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="5", nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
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
        sa.UniqueConstraint("dedupe_key", name="uq_jobs_dedupe_key"),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','dead')",
            name="ck_jobs_status",
        ),
    )
    op.create_index("ix_jobs_status_run_after", "jobs", ["status", "run_after"])

    # scheduler_state
    op.create_table(
        "scheduler_state",
        sa.Column("name", sa.Text(), primary_key=True, nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_status", sa.Text(), nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )

    # notifications & notification_reads
    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_notifications_business_user", "notifications", ["business_id", "user_id"]
    )

    op.create_table(
        "notification_reads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("notification_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "read_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["notification_id"], ["notifications.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "notification_id", "user_id", name="uq_notification_reads_notif_user"
        ),
    )

    # email_outbox_log
    op.create_table(
        "email_outbox_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reminder_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("to_domain", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("provider_message_id", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reminder_id"], ["reminders.id"], ondelete="SET NULL"),
    )


def downgrade() -> None:
    op.drop_table("email_outbox_log")
    op.drop_table("notification_reads")
    op.drop_index("ix_notifications_business_user", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("scheduler_state")
    op.drop_index("ix_jobs_status_run_after", table_name="jobs")
    op.drop_table("jobs")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_reminder_events_immutable ON reminder_events;"
    )
    op.drop_table("reminder_events")
    op.execute("DROP INDEX IF EXISTS uq_reminders_active_step;")
    op.drop_index("ix_reminders_business_invoice", table_name="reminders")
    op.drop_table("reminders")
    op.execute("DROP TRIGGER IF EXISTS trg_promises_immutable ON promises;")
    op.execute("DROP FUNCTION IF EXISTS enforce_promises_immutability();")
    op.drop_index("ix_promises_business_invoice", table_name="promises")
    op.drop_table("promises")

    op.drop_constraint(
        "ck_businesses_reminder_language", "businesses", type_="check"
    )
    op.drop_column("businesses", "reminder_language")
    op.drop_column("businesses", "contact_phone")
    op.drop_column("businesses", "contact_email")

    op.drop_column("buyers", "opted_out_at")
    op.drop_column("buyers", "reminders_opted_out")
    op.drop_constraint("ck_buyers_buyer_type", "buyers", type_="check")
    op.drop_column("buyers", "buyer_type")
