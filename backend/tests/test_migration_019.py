"""CRM-TASK-091 migration coverage for ``contacts.reply_claimed_by`` and
``contacts.reply_claimed_until``. CRM-TASK-122 stopped mapping both columns in the
model, so only the migration's own cases remain here."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_CLAIM_COLUMNS = {"reply_claimed_by", "reply_claimed_until"}


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_019", _VERSIONS / "019_add_contact_reply_claim.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(conn, step):
    with Operations.context(MigrationContext.configure(conn)):
        step()


def _columns(conn, table):
    return {column["name"]: column for column in sa.inspect(conn).get_columns(table)}


def test_migration_revises_018():
    """AC2: migration 019 has down_revision 018."""
    migration = _load_migration()
    assert migration.revision == "019"
    assert migration.down_revision == "018"


def test_upgrade_adds_claim_columns_then_downgrade_removes_them():
    """AC1 and AC2: on a minimal contacts table with only id, upgrade adds both columns
    (String(36) and DateTime, nullable, no foreign key, no index) and leaves existing rows
    NULL in both; downgrade removes them, back to the 018 shape with the rows kept."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            metadata = sa.MetaData()
            sa.Table("contacts", metadata, sa.Column("id", sa.String(36), primary_key=True))
            metadata.create_all(conn)
            conn.execute(sa.text("INSERT INTO contacts (id) VALUES ('contact-1'), ('contact-2')"))

            _run(conn, migration.upgrade)

            columns = _columns(conn, "contacts")
            assert set(columns) == {"id"} | _CLAIM_COLUMNS
            assert str(columns["reply_claimed_by"]["type"]) == "VARCHAR(36)"
            assert isinstance(columns["reply_claimed_until"]["type"], sa.DateTime)
            assert columns["reply_claimed_until"]["type"].timezone is False
            assert columns["reply_claimed_by"]["nullable"] is True
            assert columns["reply_claimed_until"]["nullable"] is True
            inspector = sa.inspect(conn)
            assert inspector.get_foreign_keys("contacts") == []
            assert inspector.get_indexes("contacts") == []

            rows = conn.execute(
                sa.text(
                    "SELECT id, reply_claimed_by, reply_claimed_until FROM contacts ORDER BY id"
                )
            ).all()
            assert [tuple(row) for row in rows] == [
                ("contact-1", None, None),
                ("contact-2", None, None),
            ]

            _run(conn, migration.downgrade)

            assert set(_columns(conn, "contacts")) == {"id"}
            rows = conn.execute(sa.text("SELECT id FROM contacts ORDER BY id")).all()
            assert [tuple(row) for row in rows] == [("contact-1",), ("contact-2",)]
    finally:
        engine.dispose()
