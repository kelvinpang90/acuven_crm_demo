"""CRM-TASK-020 migration 022: drop ``contacts.is_gateway`` and its index.

The migration runs with Alembic's ``Operations`` against a minimal ``contacts`` table
(id, is_gateway) in in-memory SQLite; the MySQL statements are checked from an offline
(``as_sql``) run with the MySQL dialect.
"""

import importlib.util
import io
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_INDEX = "idx_contacts_is_gateway"


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_022", _VERSIONS / "022_drop_contact_is_gateway.py"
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


def _columns(conn) -> dict:
    return {column["name"]: column for column in sa.inspect(conn).get_columns("contacts")}


def _indexes(conn) -> set[str]:
    return {index["name"] for index in sa.inspect(conn).get_indexes("contacts")}


def _minimal_contacts(conn) -> None:
    """contacts as it stands at 021: id and is_gateway with its index, one row each way."""
    metadata = sa.MetaData()
    table = sa.Table(
        "contacts",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("is_gateway", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    sa.Index(_INDEX, table.c.is_gateway)
    metadata.create_all(conn)
    conn.execute(sa.text("INSERT INTO contacts (id, is_gateway) VALUES ('c-gw', 1), ('c-own', 0)"))


def test_migration_revises_021():
    """AC1: migration 022 has down_revision 021."""
    migration = _load_migration()
    assert migration.revision == "022"
    assert migration.down_revision == "021"


def test_upgrade_drops_column_and_index_then_downgrade_brings_them_back_false():
    """AC1 + AC3: upgrade removes is_gateway and its index and keeps the rows; downgrade
    recreates both (boolean, not null, default false) with every row false."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _minimal_contacts(conn)

        _run(conn, migration.upgrade)
        assert "is_gateway" not in _columns(conn)
        assert _INDEX not in _indexes(conn)
        ids = conn.execute(sa.text("SELECT id FROM contacts ORDER BY id")).scalars().all()
        assert ids == ["c-gw", "c-own"]

        _run(conn, migration.downgrade)
        column = _columns(conn)["is_gateway"]
        assert isinstance(column["type"], sa.Boolean)
        assert column["nullable"] is False
        assert column["default"] is not None
        assert _INDEX in _indexes(conn)
        rows = conn.execute(sa.text("SELECT id, is_gateway FROM contacts ORDER BY id")).all()
        assert rows == [("c-gw", 0), ("c-own", 0)]

        # A row inserted without the column gets the database default.
        conn.execute(sa.text("INSERT INTO contacts (id) VALUES ('c-new')"))
        new = conn.execute(sa.text("SELECT is_gateway FROM contacts WHERE id = 'c-new'"))
        assert new.scalar_one() == 0


def test_mysql_statements():
    """AC1: on MySQL the index goes before the column; downgrade adds the column not null
    with default false, then the index."""
    migration = _load_migration()
    upgrade = _mysql_sql(migration.upgrade)
    assert upgrade.index(f"DROP INDEX {_INDEX}") < upgrade.index("DROP COLUMN is_gateway")

    downgrade = _mysql_sql(migration.downgrade)
    assert "ADD COLUMN is_gateway BOOL NOT NULL DEFAULT false" in downgrade
    assert downgrade.index("ADD COLUMN") < downgrade.index(f"CREATE INDEX {_INDEX}")
