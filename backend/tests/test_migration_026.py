"""CRM-TASK-123 migration 026: drop ``contacts.reply_claimed_by`` and
``contacts.reply_claimed_until``.

The migration runs with Alembic's ``Operations`` against a minimal ``contacts`` table
(id, name, assigned_to and the two claim columns, with an index on assigned_to) in
in-memory SQLite; the MySQL statements are checked from an offline (``as_sql``) run
with the MySQL dialect.
"""

import importlib.util
import io
import re
from datetime import datetime
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_CLAIM_COLUMNS = {"reply_claimed_by", "reply_claimed_until"}
_INDEX = "idx_contacts_assigned_to"


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_026", _VERSIONS / "026_drop_contact_reply_claim.py"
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


def _statements(sql: str) -> list[str]:
    return [statement.strip() for statement in sql.split(";") if statement.strip()]


def _columns(conn) -> dict:
    return {column["name"]: column for column in sa.inspect(conn).get_columns("contacts")}


def _indexes(conn) -> set[str]:
    return {index["name"] for index in sa.inspect(conn).get_indexes("contacts")}


def _minimal_contacts(conn) -> None:
    """contacts as it stands at 025, cut down: one row with a claim."""
    metadata = sa.MetaData()
    table = sa.Table(
        "contacts",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("assigned_to", sa.String(36), nullable=True),
        sa.Column("reply_claimed_by", sa.String(36), nullable=True),
        sa.Column("reply_claimed_until", sa.DateTime(), nullable=True),
    )
    sa.Index(_INDEX, table.c.assigned_to)
    metadata.create_all(conn)
    conn.execute(
        sa.text(
            "INSERT INTO contacts (id, name, assigned_to, reply_claimed_by, reply_claimed_until)"
            " VALUES ('c-1', 'Mei', 'u-owner', 'u-rep', :until)"
        ),
        {"until": datetime(2026, 12, 1, 10, 15)},
    )


def test_migration_revises_025():
    """AC1: migration 026 has revision 026 and down_revision 025."""
    migration = _load_migration()
    assert migration.revision == "026"
    assert migration.down_revision == "025"


def test_upgrade_drops_claim_columns_then_downgrade_adds_them_back_empty():
    """AC1 + AC2: upgrade removes both claim columns and keeps the row, the other
    columns, their values and the index; downgrade adds both back nullable (string 36
    and DateTime) with the old values gone."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _minimal_contacts(conn)

        _run(conn, migration.upgrade)
        assert set(_columns(conn)) == {"id", "name", "assigned_to"}
        assert _INDEX in _indexes(conn)
        rows = conn.execute(sa.text("SELECT id, name, assigned_to FROM contacts")).all()
        assert rows == [("c-1", "Mei", "u-owner")]

        _run(conn, migration.downgrade)
        columns = _columns(conn)
        assert _CLAIM_COLUMNS <= set(columns)
        assert str(columns["reply_claimed_by"]["type"]) == "VARCHAR(36)"
        assert isinstance(columns["reply_claimed_until"]["type"], sa.DateTime)
        assert columns["reply_claimed_by"]["nullable"] is True
        assert columns["reply_claimed_until"]["nullable"] is True
        assert _indexes(conn) == {_INDEX}
        assert sa.inspect(conn).get_foreign_keys("contacts") == []
        rows = conn.execute(
            sa.text(
                "SELECT id, name, assigned_to, reply_claimed_by, reply_claimed_until FROM contacts"
            )
        ).all()
        assert rows == [("c-1", "Mei", "u-owner", None, None)]


def test_mysql_statements_touch_only_the_claim_columns():
    """AC1 + AC2: on MySQL upgrade is exactly the two drops and downgrade exactly the two
    adds (nullable, no foreign key, no index); nothing else on contacts or elsewhere."""
    migration = _load_migration()

    upgrade = [
        re.sub(r"\s+", " ", s)
        for s in _statements(_mysql_sql(migration.upgrade))
        if not s.startswith("--")
    ]
    assert upgrade == [
        "ALTER TABLE contacts DROP COLUMN reply_claimed_until",
        "ALTER TABLE contacts DROP COLUMN reply_claimed_by",
    ]

    downgrade = [
        re.sub(r"\s+", " ", s)
        for s in _statements(_mysql_sql(migration.downgrade))
        if not s.startswith("--")
    ]
    assert len(downgrade) == 2
    assert downgrade[0].startswith("ALTER TABLE contacts ADD COLUMN reply_claimed_by VARCHAR(36)")
    assert downgrade[1].startswith("ALTER TABLE contacts ADD COLUMN reply_claimed_until DATETIME")
    for statement in downgrade:
        assert "NOT NULL" not in statement
        assert "REFERENCES" not in statement
        assert "INDEX" not in statement
