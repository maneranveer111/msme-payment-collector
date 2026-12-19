import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session


def test_audit_log_blocks_update_and_delete(db_session: Session) -> None:
    business_id = uuid.uuid4()
    db_session.execute(
        text(
            "INSERT INTO businesses (id, name, enterprise_class, activity) "
            "VALUES (:id, :name, 'micro', 'manufacturing')"
        ),
        {"id": business_id, "name": "Test Engineering Works"},
    )
    row = db_session.execute(
        text(
            """
            INSERT INTO audit_log (business_id, action, entity_type, entity_id, payload)
            VALUES (:business_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb))
            RETURNING id
            """
        ),
        {
            "business_id": business_id,
            "action": "invoice.created",
            "entity_type": "invoice",
            "entity_id": "INV-001",
            "payload": '{"amount": "100000.00"}',
        },
    ).one()
    db_session.commit()
    audit_id = row.id

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("UPDATE audit_log SET action = 'tampered' WHERE id = :id"),
            {"id": audit_id},
        )
    db_session.rollback()

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("DELETE FROM audit_log WHERE id = :id"),
            {"id": audit_id},
        )
    db_session.rollback()
