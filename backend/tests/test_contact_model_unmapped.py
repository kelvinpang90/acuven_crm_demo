"""The Contact model no longer maps the gateway flag (CRM-TASK-019).

docs/chatbot-replies.md section 8 and section 14, item 12: the column and its
index stay in the database (with a database default of false) until
CRM-TASK-020 drops them; the model stops mapping both so the running and the
rollback version are already free of it when that happens. The expected sets
below are spelled out in full, so a column or index coming back under the old
name fails them.

CRM-TASK-122 does the same for reply_claimed_by and reply_claimed_until
(docs/chatbot-workbench.md section 7, step 1, and section 18, item 9): both
columns stay in the database until CRM-TASK-123 drops them, and the model no
longer maps them.
"""

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Base
from app.models.contact import Contact

EXPECTED_COLUMNS = {
    "id",
    "name",
    "company",
    "industry",
    "email",
    "phone",
    "address",
    "notes",
    "assigned_to",
    "last_contact",
    "tags",
    "is_archived",
    "autocount_customer_code",
    "whatsapp_bsuid",
    "wa_handover_active",
    "wa_handover_expires_at",
    "wa_handover_updated_at",
    "wa_conversation_ref",
    "owner_set_at",
    "deleted_at",
    "created_at",
    "updated_at",
}

# Written and read back as raw text: SQLite stores the string unchanged, so equality
# shows the unmapped column was left alone.
CLAIMED_UNTIL = "2026-12-01 09:30:00.000000"

EXPECTED_INDEXES = {
    "idx_industry",
    "idx_assigned_to",
    "idx_deleted_at",
    "idx_is_archived",
    "idx_autocount_customer_code",
    "idx_contacts_whatsapp_bsuid",
    "idx_contacts_phone",
}


def test_model_columns_leave_out_the_gateway_flag():
    """AC1 / AC4: the model's columns are exactly the ones still in use, without the gateway flag.
    CRM-TASK-122 AC1 and AC3: nor the two reply claim columns."""
    assert {c.name for c in Contact.__table__.columns} == EXPECTED_COLUMNS


def test_model_indexes_leave_out_the_gateway_index():
    """AC1: the model no longer declares the gateway flag's index."""
    assert {i.name for i in Contact.__table__.indexes} == EXPECTED_INDEXES


async def test_new_contact_is_created_on_tables_built_from_the_model(async_session_maker):
    """AC4: on tables created from the model a new contact is inserted and read back."""
    async with async_session_maker() as session:
        session.add(Contact(id="c-new", name="New visitor", phone="60123456789"))
        await session.commit()

    async with async_session_maker() as session:
        contact = (await session.execute(select(Contact).where(Contact.id == "c-new"))).scalar_one()

    assert contact.name == "New visitor"
    assert contact.phone == "60123456789"
    assert contact.wa_handover_active is False


def test_contacts_work_on_the_old_table_with_claim_columns():
    """CRM-TASK-122 AC4: on the table as the running database still has it (built from the
    model, then the two nullable claim columns added by hand), a contact is created, read
    and updated, and both claim columns keep their values."""
    engine = sa.create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine, tables=[Contact.__table__])
        with engine.begin() as conn:
            conn.execute(sa.text("ALTER TABLE contacts ADD COLUMN reply_claimed_by VARCHAR(36)"))
            conn.execute(sa.text("ALTER TABLE contacts ADD COLUMN reply_claimed_until DATETIME"))

        with Session(engine) as session:
            session.add(Contact(id="c-old", name="Old visitor"))
            session.commit()
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE contacts SET reply_claimed_by = 'u-rep', reply_claimed_until = :until"
                    " WHERE id = 'c-old'"
                ),
                {"until": CLAIMED_UNTIL},
            )

        with Session(engine) as session:
            session.add(Contact(id="c-new", name="New visitor", phone="60123456789"))
            session.commit()

        with Session(engine) as session:
            old = session.execute(select(Contact).where(Contact.id == "c-old")).scalar_one()
            new = session.execute(select(Contact).where(Contact.id == "c-new")).scalar_one()
            assert old.name == "Old visitor"
            assert new.phone == "60123456789"
            old.name = "Renamed visitor"
            new.assigned_to = "u-rep"
            session.commit()

        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT id, name, assigned_to, reply_claimed_by, reply_claimed_until"
                    " FROM contacts ORDER BY id"
                )
            ).all()
        assert [tuple(row) for row in rows] == [
            ("c-new", "New visitor", "u-rep", None, None),
            ("c-old", "Renamed visitor", None, "u-rep", CLAIMED_UNTIL),
        ]
    finally:
        engine.dispose()
