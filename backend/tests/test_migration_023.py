"""CRM-TASK-106 migration 023: ``contacts.owner_set_at`` (backfilled) and the
``chatbot_owner_outbox`` table.

The migration runs with Alembic's ``Operations`` against a minimal ``contacts`` table
(id, deleted_at; one live and one soft-deleted row) in in-memory SQLite; the MySQL
statements are checked from an offline (``as_sql``) run with the MySQL dialect.
"""

import importlib.util
import io
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Session

from app.database import Base
from app.models.chatbot_owner_outbox import ChatbotOwnerOutbox
from app.models.contact import Contact

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_OUTBOX = "chatbot_owner_outbox"
_INDEX = "idx_owner_outbox_next_attempt"
_OUTBOX_COLUMNS = {
    "id": False,
    "contact_id": False,
    "phone": True,
    "bsuid": True,
    "owner_ref": True,
    "owner_set_at": False,
    "attempts": False,
    "next_attempt_at": False,
    "last_error": True,
    "created_at": False,
}


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_023", _VERSIONS / "023_add_owner_set_at_and_owner_outbox.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(conn, step):
    with Operations.context(MigrationContext.configure(conn)):
        step()


def _mysql_sql(step) -> str:
    buffer = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="mysql", opts={"as_sql": True, "output_buffer": buffer}
    )
    with Operations.context(context):
        step()
    return buffer.getvalue()


def _columns(conn, table) -> dict:
    return {column["name"]: column for column in sa.inspect(conn).get_columns(table)}


def _indexes(conn, table) -> dict:
    return {
        index["name"]: (index["column_names"], bool(index["unique"]))
        for index in sa.inspect(conn).get_indexes(table)
    }


def _minimal_contacts(conn) -> None:
    """contacts as far as 023 needs it: id and deleted_at, one live row, one soft-deleted."""
    metadata = sa.MetaData()
    sa.Table(
        "contacts",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    )
    metadata.create_all(conn)
    conn.execute(
        sa.text(
            "INSERT INTO contacts (id, deleted_at)"
            " VALUES ('c-live', NULL), ('c-deleted', '2026-12-01 00:00:00')"
        )
    )


def _owner_set_ats(conn) -> dict:
    contacts = sa.table("contacts", sa.column("id"), sa.column("owner_set_at", sa.DateTime()))
    return dict(conn.execute(sa.select(contacts.c.id, contacts.c.owner_set_at)).all())


def _utc_now_to_millisecond() -> datetime:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


def test_migration_revises_022():
    """AC1: migration 023 has down_revision 022."""
    migration = _load_migration()
    assert migration.revision == "023"
    assert migration.down_revision == "022"


def test_upgrade_backfills_and_creates_outbox_then_downgrade_removes_both():
    """AC1, AC2 and AC3: upgrade adds owner_set_at (nullable), fills every contact,
    soft-deleted included, with one UTC moment cut to the millisecond, and creates the
    outbox table with its index and no foreign keys; downgrade removes the table, the
    index and the column and keeps the rows."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_contacts(conn)

            before = _utc_now_to_millisecond()
            _run(conn, migration.upgrade)
            after = datetime.now(timezone.utc).replace(tzinfo=None)

            column = _columns(conn, "contacts")["owner_set_at"]
            assert column["nullable"] is True
            backfilled = _owner_set_ats(conn)
            assert set(backfilled) == {"c-live", "c-deleted"}
            moments = set(backfilled.values())
            assert len(moments) == 1
            (moment,) = moments
            assert isinstance(moment, datetime)
            assert moment.microsecond % 1000 == 0
            assert before <= moment <= after

            inspector = sa.inspect(conn)
            assert _OUTBOX in inspector.get_table_names()
            outbox = _columns(conn, _OUTBOX)
            assert {name: c["nullable"] for name, c in outbox.items()} == _OUTBOX_COLUMNS
            assert inspector.get_pk_constraint(_OUTBOX)["constrained_columns"] == ["id"]
            assert inspector.get_foreign_keys(_OUTBOX) == []
            assert _indexes(conn, _OUTBOX) == {_INDEX: (["next_attempt_at"], False)}

            # attempts takes the database default 0 when the insert leaves it out.
            conn.execute(
                sa.text(
                    "INSERT INTO chatbot_owner_outbox"
                    " (contact_id, owner_set_at, next_attempt_at, created_at)"
                    " VALUES ('c-live', '2026-12-10 08:00:00.123000',"
                    " '2026-12-10 08:00:00', '2026-12-10 08:00:00')"
                )
            )
            assert conn.execute(sa.text("SELECT id, attempts FROM chatbot_owner_outbox")).all() == [
                (1, 0)
            ]

            _run(conn, migration.downgrade)

            inspector = sa.inspect(conn)
            assert _OUTBOX not in inspector.get_table_names()
            assert set(_columns(conn, "contacts")) == {"id", "deleted_at"}
            ids = conn.execute(sa.text("SELECT id FROM contacts ORDER BY id")).scalars().all()
            assert ids == ["c-deleted", "c-live"]
    finally:
        engine.dispose()


def test_mysql_statements_use_datetime_3():
    """AC1 and AC2: on MySQL both owner_set_at columns are DATETIME(3) (nullable on
    contacts, not null in the outbox), the backfill is one UPDATE of all contacts, and the
    outbox gets its index and no foreign key; downgrade drops the table and the column."""
    migration = _load_migration()
    upgrade = _mysql_sql(migration.upgrade)
    assert "ADD COLUMN owner_set_at DATETIME(3)" in upgrade
    assert "ADD COLUMN owner_set_at DATETIME(3) NOT NULL" not in upgrade
    assert "owner_set_at DATETIME(3) NOT NULL" in upgrade
    (update,) = [line for line in upgrade.splitlines() if line.startswith("UPDATE contacts")]
    # Offline mode without literal_binds renders the :now parameter as the MySQL
    # placeholder; the moment itself is checked by the SQLite upgrade test.
    assert update.startswith("UPDATE contacts SET owner_set_at =")
    assert "WHERE" not in update
    assert f"CREATE INDEX {_INDEX} ON {_OUTBOX} (next_attempt_at)" in upgrade
    assert "FOREIGN KEY" not in upgrade
    assert upgrade.index("ADD COLUMN owner_set_at") < upgrade.index("UPDATE contacts")

    downgrade = _mysql_sql(migration.downgrade)
    assert f"DROP TABLE {_OUTBOX}" in downgrade
    assert "DROP COLUMN owner_set_at" in downgrade


def test_downgrade_docstring_states_what_is_lost():
    """AC3: the migration docstring says downgrade loses the set times and unsent notifications."""
    doc = _load_migration().__doc__
    assert "owner set time" in doc
    assert "notification not yet sent" in doc


def test_model_matches_migration():
    """AC4: tables built from the models reflect like the migrated ones: same outbox column
    names, types, nullability and defaults, the same index, and contacts.owner_set_at
    nullable; on MySQL the model's millisecond columns compile to DATETIME(3)."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    model_engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_contacts(conn)
            _run(conn, migration.upgrade)
            migrated_contact = _columns(conn, "contacts")["owner_set_at"]
            migrated_outbox = _columns(conn, _OUTBOX)
            migrated_indexes = _indexes(conn, _OUTBOX)

        Base.metadata.create_all(
            model_engine, tables=[Contact.__table__, ChatbotOwnerOutbox.__table__]
        )
        with model_engine.connect() as conn:
            model_contact = _columns(conn, "contacts")["owner_set_at"]
            model_outbox = _columns(conn, _OUTBOX)
            model_indexes = _indexes(conn, _OUTBOX)
            assert sa.inspect(conn).get_foreign_keys(_OUTBOX) == []

        def shape(column):
            return (str(column["type"]), column["nullable"], column["default"])

        assert shape(migrated_contact) == shape(model_contact)
        assert set(migrated_outbox) == set(model_outbox) == set(_OUTBOX_COLUMNS)
        for name in _OUTBOX_COLUMNS:
            assert shape(migrated_outbox[name]) == shape(model_outbox[name]), name
        assert migrated_indexes == model_indexes == {_INDEX: (["next_attempt_at"], False)}
    finally:
        engine.dispose()
        model_engine.dispose()

    dialect = mysql.dialect()
    assert Contact.__table__.c.owner_set_at.type.compile(dialect=dialect) == "DATETIME(3)"
    assert (
        ChatbotOwnerOutbox.__table__.c.owner_set_at.type.compile(dialect=dialect) == "DATETIME(3)"
    )


def test_model_round_trips_an_outbox_row_and_owner_set_at():
    """AC4: on tables built from the models a contact keeps its millisecond owner_set_at and an
    outbox row gets an id and attempts 0 without setting them."""
    moment = datetime(2026, 12, 10, 8, 0, 0, 123000)
    engine = sa.create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine, tables=[Contact.__table__, ChatbotOwnerOutbox.__table__])
        with Session(engine) as session:
            session.add(Contact(id="c-1", name="C1", owner_set_at=moment))
            session.add(
                ChatbotOwnerOutbox(
                    contact_id="c-1",
                    phone="60123456789",
                    owner_ref="u-1",
                    owner_set_at=moment,
                    next_attempt_at=datetime(2026, 12, 10, 8, 0, 0),
                )
            )
            session.flush()
            session.expire_all()

            assert session.get(Contact, "c-1").owner_set_at == moment
            row = session.execute(sa.select(ChatbotOwnerOutbox)).scalar_one()
            assert row.id == 1
            assert row.attempts == 0
            assert row.owner_set_at == moment
            assert row.bsuid is None
            assert row.created_at is not None
    finally:
        engine.dispose()


def test_contact_dict_leaves_out_owner_set_at():
    """AC4: the contact dict handed to the API does not carry owner_set_at."""
    from app.services.contact_service import _contact_to_dict

    contact = Contact(
        id="c-1",
        name="C1",
        owner_set_at=datetime(2026, 12, 10, 8, 0, 0, 123000),
        created_at=datetime(2026, 12, 10),
        updated_at=datetime(2026, 12, 10),
    )
    assert "owner_set_at" not in _contact_to_dict(contact)
