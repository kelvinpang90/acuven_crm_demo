"""CRM-TASK-131 migration 024: ``deals.lost_reason``, ``deals.lost_note`` and
``deals.lost_at`` with the index ``idx_deal_lost_at``.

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
_INDEX = "idx_deal_lost_at"
_NEW_COLUMNS = {"lost_reason": "VARCHAR(20)", "lost_note": "VARCHAR(300)", "lost_at": "DATETIME"}
_EXISTING_COLUMNS = {"id", "title", "status", "amount", "won_at", "created_at"}
_ROW_SQL = "SELECT id, title, status, amount, won_at, created_at FROM deals"


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_024", _VERSIONS / "024_add_deal_lost_fields.py"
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
    """deals as far as 024 needs it: a few existing columns, the won_at index, one row."""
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
            " VALUES ('d-lost', 'Lost deal', 'lost', 12000.00, NULL, '2026-12-01 08:00:00')"
        )
    )


def test_migration_revises_023():
    """AC1: migration 024 has revision 024 and down_revision 023."""
    migration = _load_migration()
    assert migration.revision == "024"
    assert migration.down_revision == "023"


def test_upgrade_adds_columns_and_index_then_downgrade_removes_them():
    """AC1 and AC2: upgrade adds the three nullable columns with no default and the
    lost_at index and leaves the existing row and its values as they were (new columns
    NULL); downgrade removes the index and the three columns and keeps the row."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_deals(conn)
            rows_before = conn.execute(sa.text(_ROW_SQL)).all()
            indexes_before = _indexes(conn, "deals")

            _run(conn, migration.upgrade)

            columns = _columns(conn, "deals")
            assert set(columns) == _EXISTING_COLUMNS | set(_NEW_COLUMNS)
            for name, type_ in _NEW_COLUMNS.items():
                assert str(columns[name]["type"]) == type_, name
                assert columns[name]["nullable"] is True, name
                assert columns[name]["default"] is None, name
            assert _indexes(conn, "deals") == {
                **indexes_before,
                _INDEX: (["lost_at"], False),
            }
            assert conn.execute(sa.text(_ROW_SQL)).all() == rows_before
            assert conn.execute(
                sa.text("SELECT lost_reason, lost_note, lost_at FROM deals")
            ).all() == [(None, None, None)]

            _run(conn, migration.downgrade)

            assert set(_columns(conn, "deals")) == _EXISTING_COLUMNS
            assert _indexes(conn, "deals") == indexes_before
            assert conn.execute(sa.text(_ROW_SQL)).all() == rows_before
    finally:
        engine.dispose()


def test_mysql_statements_touch_only_the_three_columns_and_the_index():
    """AC1 and AC2: on MySQL upgrade is exactly three nullable ADD COLUMNs without a
    default and one CREATE INDEX, with no UPDATE of existing rows; downgrade is exactly
    the DROP INDEX and the three DROP COLUMNs."""
    migration = _load_migration()
    assert _mysql_statements(migration.upgrade) == [
        "ALTER TABLE deals ADD COLUMN lost_reason VARCHAR(20)",
        "ALTER TABLE deals ADD COLUMN lost_note VARCHAR(300)",
        "ALTER TABLE deals ADD COLUMN lost_at DATETIME",
        f"CREATE INDEX {_INDEX} ON deals (lost_at)",
    ]
    assert _mysql_statements(migration.downgrade) == [
        f"DROP INDEX {_INDEX} ON deals",
        "ALTER TABLE deals DROP COLUMN lost_at",
        "ALTER TABLE deals DROP COLUMN lost_note",
        "ALTER TABLE deals DROP COLUMN lost_reason",
    ]


def test_downgrade_docstring_states_what_is_lost():
    """AC2: the migration docstring says downgrade loses what was filled and does not restore it."""
    doc = _load_migration().__doc__
    assert "Downgrade is lossy" in doc
    assert "not restored" in doc


def test_model_matches_migration():
    """AC3: the deals table built from the model has the three columns with the same
    types, nullability and defaults as the migrated table and the same lost_at index;
    lost_reason is a plain string, not a database enum, and on MySQL the columns
    compile to VARCHAR(20), VARCHAR(300) and DATETIME."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    model_engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_deals(conn)
            _run(conn, migration.upgrade)
            migrated = _columns(conn, "deals")
            migrated_index = _indexes(conn, "deals")[_INDEX]

        Base.metadata.create_all(model_engine, tables=[Deal.__table__])
        with model_engine.connect() as conn:
            model = _columns(conn, "deals")
            model_index = _indexes(conn, "deals")[_INDEX]

        def shape(column):
            return (str(column["type"]), column["nullable"], column["default"])

        for name in _NEW_COLUMNS:
            assert shape(migrated[name]) == shape(model[name]), name
        assert migrated_index == model_index == (["lost_at"], False)
    finally:
        engine.dispose()
        model_engine.dispose()

    columns = Deal.__table__.c
    assert not isinstance(columns.lost_reason.type, sa.Enum)
    for name in _NEW_COLUMNS:
        assert columns[name].default is None, name
        assert columns[name].server_default is None, name
    dialect = mysql.dialect()
    for name, type_ in _NEW_COLUMNS.items():
        assert columns[name].type.compile(dialect=dialect) == type_, name
