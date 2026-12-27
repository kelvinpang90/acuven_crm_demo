"""CRM-TASK-158 migration 029: ``deals.expected_close_date``.

The migration runs with Alembic's ``Operations`` against a minimal ``deals`` table
(id, title, status, amount, won_at, created_at and the won_at index; one row) in
in-memory SQLite; the MySQL statements are checked from an offline (``as_sql``) run
with the MySQL dialect.
"""

import importlib.util
import io
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import mysql

from app.database import Base
from app.models.deal import Deal

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_COLUMN = "expected_close_date"
_EXISTING_COLUMNS = {"id", "title", "status", "amount", "won_at", "created_at"}
_ROW_SQL = "SELECT id, title, status, amount, won_at, created_at FROM deals"


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_029", _VERSIONS / "029_add_deal_expected_close_date.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(conn, step):
    with Operations.context(MigrationContext.configure(conn)):
        step()


def _mysql_statements(step) -> list:
    buffer = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="mysql", opts={"as_sql": True, "output_buffer": buffer}
    )
    with Operations.context(context):
        step()
    statements = (" ".join(part.split()) for part in buffer.getvalue().split(";"))
    return [statement for statement in statements if statement]


def _columns(conn, table) -> dict:
    return {column["name"]: column for column in sa.inspect(conn).get_columns(table)}


def _indexes(conn, table) -> dict:
    return {
        index["name"]: (index["column_names"], bool(index["unique"]))
        for index in sa.inspect(conn).get_indexes(table)
    }


def _minimal_deals(conn) -> None:
    """deals as far as 029 needs it: a few existing columns, the won_at index, one row."""
    metadata = sa.MetaData()
    sa.Table(
        "deals",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("amount", sa.DECIMAL(15, 2), nullable=False),
        sa.Column("won_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Index("idx_deal_won_at", "won_at"),
    )
    metadata.create_all(conn)
    conn.execute(
        sa.text(
            "INSERT INTO deals (id, title, status, amount, won_at, created_at)"
            " VALUES ('d-open', 'Open deal', 'negotiating', 50000.00, NULL,"
            " '2026-12-01 08:00:00')"
        )
    )


def test_migration_revises_028():
    """AC1: migration 029 has revision 029 and down_revision 028."""
    migration = _load_migration()
    assert migration.revision == "029"
    assert migration.down_revision == "028"


def test_upgrade_adds_column_then_downgrade_removes_it():
    """AC1 and AC2: upgrade adds expected_close_date as a nullable DATE with no
    default and no index, and leaves the existing row and its values as they were
    (new column NULL); downgrade removes the column and keeps the row."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_deals(conn)
            rows_before = conn.execute(sa.text(_ROW_SQL)).all()
            indexes_before = _indexes(conn, "deals")

            _run(conn, migration.upgrade)

            columns = _columns(conn, "deals")
            assert set(columns) == _EXISTING_COLUMNS | {_COLUMN}
            assert str(columns[_COLUMN]["type"]) == "DATE"
            assert columns[_COLUMN]["nullable"] is True
            assert columns[_COLUMN]["default"] is None
            assert _indexes(conn, "deals") == indexes_before
            assert conn.execute(sa.text(_ROW_SQL)).all() == rows_before
            assert conn.execute(sa.text(f"SELECT {_COLUMN} FROM deals")).all() == [(None,)]

            _run(conn, migration.downgrade)

            assert set(_columns(conn, "deals")) == _EXISTING_COLUMNS
            assert _indexes(conn, "deals") == indexes_before
            assert conn.execute(sa.text(_ROW_SQL)).all() == rows_before
    finally:
        engine.dispose()


def test_mysql_statements_touch_only_the_one_column():
    """AC1 and AC2: on MySQL upgrade is exactly one nullable ADD COLUMN of type DATE
    without a default, with no index and no UPDATE of existing rows; downgrade is
    exactly the one DROP COLUMN."""
    migration = _load_migration()
    assert _mysql_statements(migration.upgrade) == [
        f"ALTER TABLE deals ADD COLUMN {_COLUMN} DATE",
    ]
    assert _mysql_statements(migration.downgrade) == [
        f"ALTER TABLE deals DROP COLUMN {_COLUMN}",
    ]


def test_downgrade_docstring_states_what_is_lost():
    """AC2: the migration docstring says downgrade loses the filled dates and does not restore them."""
    doc = _load_migration().__doc__
    assert "Downgrade is lossy" in doc
    assert "not restored" in doc


def test_model_matches_migration():
    """AC3: the deals table built from the model has expected_close_date with the
    same type, nullability and default as the migrated table, no index on it, no
    Python or server default, and on MySQL the column compiles to DATE."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    model_engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_deals(conn)
            _run(conn, migration.upgrade)
            migrated = _columns(conn, "deals")[_COLUMN]

        Base.metadata.create_all(model_engine, tables=[Deal.__table__])
        with model_engine.connect() as conn:
            model = _columns(conn, "deals")[_COLUMN]
            model_indexes = _indexes(conn, "deals")

        def shape(column):
            return (str(column["type"]), column["nullable"], column["default"])

        assert shape(migrated) == shape(model) == ("DATE", True, None)
        assert all(_COLUMN not in columns for columns, _ in model_indexes.values())
    finally:
        engine.dispose()
        model_engine.dispose()

    column = Deal.__table__.c[_COLUMN]
    assert isinstance(column.type, sa.Date)
    assert not isinstance(column.type, sa.DateTime)
    assert column.default is None
    assert column.server_default is None
    assert column.type.compile(dialect=mysql.dialect()) == "DATE"
