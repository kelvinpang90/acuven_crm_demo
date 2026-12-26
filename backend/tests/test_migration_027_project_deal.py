"""CRM-TASK-140 migration 027: ``projects.deal_id`` with the unique index
``idx_project_deal_id``.

The migration runs with Alembic's ``Operations`` against a minimal ``projects`` table
(id, customer_name, project_manager, current_step, deleted_at, created_at, updated_at
and the two existing indexes; two rows) in in-memory SQLite; the MySQL statements are
checked from an offline (``as_sql``) run with the MySQL dialect.
"""

import importlib.util
import io
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import mysql

from app.database import Base
from app.models.project import Project

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_INDEX = "idx_project_deal_id"
_EXISTING_COLUMNS = {
    "id",
    "customer_name",
    "project_manager",
    "current_step",
    "deleted_at",
    "created_at",
    "updated_at",
}
_ROW_SQL = (
    "SELECT id, customer_name, project_manager, current_step, deleted_at, created_at,"
    " updated_at FROM projects ORDER BY id"
)
_INSERT_SQL = (
    "INSERT INTO projects (id, customer_name, project_manager, current_step, created_at,"
    " updated_at, deal_id) VALUES (:id, 'New', '', 1, '2026-12-26 08:00:00',"
    " '2026-12-26 08:00:00', :deal_id)"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_027", _VERSIONS / "027_add_project_deal_id.py"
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


def _minimal_projects(conn) -> None:
    """projects as far as 027 needs it: a few existing columns, the two indexes, two rows."""
    metadata = sa.MetaData()
    sa.Table(
        "projects",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("project_manager", sa.String(100), nullable=False, server_default=""),
        sa.Column("current_step", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Index("idx_project_manager", "project_manager"),
        sa.Index("idx_project_deleted_at", "deleted_at"),
    )
    metadata.create_all(conn)
    conn.execute(
        sa.text(
            "INSERT INTO projects (id, customer_name, project_manager, current_step,"
            " deleted_at, created_at, updated_at) VALUES"
            " ('p-1', 'Alice Tan', 'Ahmad', 3, NULL, '2026-12-01 08:00:00',"
            " '2026-12-02 09:00:00'),"
            " ('p-2', 'Ben Lim', 'Mei', 12, '2026-12-10 10:00:00', '2026-11-01 08:00:00',"
            " '2026-12-10 10:00:00')"
        )
    )


def test_migration_revises_026():
    """AC1: migration 027 has revision 027 and down_revision 026."""
    migration = _load_migration()
    assert migration.revision == "027"
    assert migration.down_revision == "026"


def test_upgrade_adds_column_and_unique_index_then_downgrade_removes_them():
    """AC1 and AC2: upgrade adds deal_id (VARCHAR(36), nullable, no default) and the
    unique index and leaves both rows and their values as they were (deal_id NULL);
    downgrade removes the index and the column and keeps the rows and other values,
    even when a row had a deal_id."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_projects(conn)
            rows_before = conn.execute(sa.text(_ROW_SQL)).all()
            indexes_before = _indexes(conn, "projects")

            _run(conn, migration.upgrade)

            columns = _columns(conn, "projects")
            assert set(columns) == _EXISTING_COLUMNS | {"deal_id"}
            assert str(columns["deal_id"]["type"]) == "VARCHAR(36)"
            assert columns["deal_id"]["nullable"] is True
            assert columns["deal_id"]["default"] is None
            assert _indexes(conn, "projects") == {
                **indexes_before,
                _INDEX: (["deal_id"], True),
            }
            assert conn.execute(sa.text(_ROW_SQL)).all() == rows_before
            assert conn.execute(sa.text("SELECT deal_id FROM projects")).all() == [
                (None,),
                (None,),
            ]

            conn.execute(sa.text("UPDATE projects SET deal_id = 'd-1' WHERE id = 'p-1'"))

            _run(conn, migration.downgrade)

            assert set(_columns(conn, "projects")) == _EXISTING_COLUMNS
            assert _indexes(conn, "projects") == indexes_before
            assert conn.execute(sa.text(_ROW_SQL)).all() == rows_before
    finally:
        engine.dispose()


def test_unique_index_allows_many_nulls_and_rejects_a_second_row_for_one_deal():
    """AC1: after upgrade any number of projects may have deal_id NULL, and a second
    project with the same deal_id cannot be inserted."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.connect() as conn:
            _minimal_projects(conn)
            _run(conn, migration.upgrade)
            conn.execute(sa.text(_INSERT_SQL), {"id": "p-3", "deal_id": None})
            conn.execute(sa.text(_INSERT_SQL), {"id": "p-4", "deal_id": "d-1"})
            conn.commit()
            assert (
                conn.execute(
                    sa.text("SELECT COUNT(*) FROM projects WHERE deal_id IS NULL")
                ).scalar()
                == 3
            )

            with pytest.raises(sa.exc.IntegrityError):
                conn.execute(sa.text(_INSERT_SQL), {"id": "p-5", "deal_id": "d-1"})
            conn.rollback()

            assert conn.execute(sa.text("SELECT id FROM projects WHERE deal_id = 'd-1'")).all() == [
                ("p-4",)
            ]
    finally:
        engine.dispose()


def test_mysql_statements_touch_only_the_column_and_the_index():
    """AC1 and AC2: on MySQL upgrade is exactly one nullable ADD COLUMN without a
    default or foreign key and one CREATE UNIQUE INDEX, with no UPDATE of existing
    rows; downgrade is exactly the DROP INDEX and then the DROP COLUMN."""
    migration = _load_migration()
    assert _mysql_statements(migration.upgrade) == [
        "ALTER TABLE projects ADD COLUMN deal_id VARCHAR(36)",
        f"CREATE UNIQUE INDEX {_INDEX} ON projects (deal_id)",
    ]
    assert _mysql_statements(migration.downgrade) == [
        f"DROP INDEX {_INDEX} ON projects",
        "ALTER TABLE projects DROP COLUMN deal_id",
    ]


def test_downgrade_docstring_states_what_is_lost():
    """AC2: the migration docstring says downgrade loses the links and does not restore them."""
    doc = _load_migration().__doc__
    assert "Downgrade is lossy" in doc
    assert "not restored" in doc


def test_model_matches_migration():
    """AC3: the projects table built from the model has deal_id with the same type,
    nullability and default as the migrated table and the same unique index; the model
    column has no default, no server default and no foreign key, and on MySQL compiles
    to VARCHAR(36)."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    model_engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_projects(conn)
            _run(conn, migration.upgrade)
            migrated = _columns(conn, "projects")["deal_id"]
            migrated_index = _indexes(conn, "projects")[_INDEX]

        Base.metadata.create_all(model_engine, tables=[Project.__table__])
        with model_engine.connect() as conn:
            model = _columns(conn, "projects")["deal_id"]
            model_index = _indexes(conn, "projects")[_INDEX]

        def shape(column):
            return (str(column["type"]), column["nullable"], column["default"])

        assert shape(migrated) == shape(model)
        assert migrated_index == model_index == (["deal_id"], True)
    finally:
        engine.dispose()
        model_engine.dispose()

    column = Project.__table__.c.deal_id
    assert column.default is None
    assert column.server_default is None
    assert not column.foreign_keys
    assert column.type.compile(dialect=mysql.dialect()) == "VARCHAR(36)"
