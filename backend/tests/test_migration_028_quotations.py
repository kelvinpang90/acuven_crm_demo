"""CRM-TASK-146 migration 028: the ``quotations`` table with the index
``idx_quotation_deal_id``.

The migration runs with Alembic's ``Operations`` against an empty in-memory SQLite
database (the table depends on no other table); the MySQL statements are checked from
an offline (``as_sql``) run with the MySQL dialect.
"""

import importlib.util
import io
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Session

from app.database import Base
from app.models.quotation import Quotation

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_TABLE = "quotations"
_INDEX = "idx_quotation_deal_id"
# name -> (MySQL type, nullable), as in docs/quotation.md 3.1.
_COLUMNS = {
    "id": ("INTEGER", False),
    "deal_id": ("VARCHAR(36)", False),
    "status": ("VARCHAR(10)", False),
    "version": ("INTEGER", False),
    "customer_name": ("VARCHAR(100)", False),
    "customer_company": ("VARCHAR(200)", False),
    "customer_address": ("VARCHAR(300)", False),
    "items": ("JSON", False),
    "subtotal": ("DECIMAL(15, 2)", False),
    "discount": ("DECIMAL(15, 2)", False),
    "tax_rate": ("DECIMAL(5, 2)", False),
    "tax_amount": ("DECIMAL(15, 2)", False),
    "total": ("DECIMAL(15, 2)", False),
    "terms": ("TEXT", False),
    "validity_days": ("INTEGER", False),
    "issue_date": ("DATE", True),
    "valid_until": ("DATE", True),
    "seller": ("JSON", True),
    "created_by": ("VARCHAR(36)", False),
    "issued_by": ("VARCHAR(36)", True),
    "issued_at": ("DATETIME", True),
    "created_at": ("DATETIME", False),
    "updated_at": ("DATETIME", False),
}
_NULLABLE = {"seller", "issue_date", "valid_until", "issued_by", "issued_at"}
_INSERT_SQL = (
    "INSERT INTO quotations (deal_id, status, version, customer_name, customer_company,"
    " customer_address, items, subtotal, discount, tax_rate, tax_amount, total, terms,"
    " validity_days, created_by, created_at, updated_at) VALUES (:deal_id, 'draft', 1,"
    " 'Jason Lee', '', '', '[]', 10.00, 0.00, 8.00, 0.80, 10.80, '', 30, 'u-1',"
    " '2026-12-26 08:00:00', '2026-12-26 08:00:00')"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_028", _VERSIONS / "028_add_quotations.py"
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


def test_migration_revises_027():
    """AC1: migration 028 has revision 028 and down_revision 027."""
    migration = _load_migration()
    assert migration.revision == "028"
    assert migration.down_revision == "027"


def test_upgrade_creates_table_and_index_then_downgrade_removes_them():
    """AC1 and AC2: upgrade creates quotations with the columns of design 3.1, only seller,
    issue_date, valid_until, issued_by and issued_at nullable, id the integer primary key
    that numbers new rows by itself, no foreign key, and the non-unique index on deal_id;
    downgrade removes the index and the table, rows and all."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            assert sa.inspect(conn).get_table_names() == []

            _run(conn, migration.upgrade)

            inspector = sa.inspect(conn)
            assert inspector.get_table_names() == [_TABLE]
            columns = _columns(conn, _TABLE)
            assert list(columns) == list(_COLUMNS)
            assert {name for name, c in columns.items() if c["nullable"]} == _NULLABLE
            assert str(columns["id"]["type"]) == "INTEGER"
            assert inspector.get_pk_constraint(_TABLE)["constrained_columns"] == ["id"]
            assert inspector.get_foreign_keys(_TABLE) == []
            assert _indexes(conn, _TABLE) == {_INDEX: (["deal_id"], False)}

            conn.execute(sa.text(_INSERT_SQL), {"deal_id": "d-1"})
            conn.execute(sa.text(_INSERT_SQL), {"deal_id": "d-1"})
            assert conn.execute(
                sa.text("SELECT id, deal_id FROM quotations ORDER BY id")
            ).all() == [
                (1, "d-1"),
                (2, "d-1"),
            ]

            _run(conn, migration.downgrade)

            assert sa.inspect(conn).get_table_names() == []
    finally:
        engine.dispose()


def test_mysql_statements_touch_only_the_table_and_the_index():
    """AC1 and AC2: on MySQL upgrade is exactly one CREATE TABLE quotations, with id
    INTEGER NOT NULL AUTO_INCREMENT as the primary key, every column of design 3.1 with
    its type and NULL / NOT NULL, no foreign key and no enum, and one CREATE INDEX on
    deal_id; downgrade is exactly the DROP INDEX and then the DROP TABLE."""
    migration = _load_migration()
    create_table, create_index = _mysql_statements(migration.upgrade)
    assert create_table.startswith(f"CREATE TABLE {_TABLE} (")
    assert " id INTEGER NOT NULL AUTO_INCREMENT," in create_table
    for name, (type_, nullable) in _COLUMNS.items():
        if name == "id":
            continue
        expected = f" {name} {type_}," if nullable else f" {name} {type_} NOT NULL,"
        assert expected in create_table, name
    assert create_table.endswith("PRIMARY KEY (id) )")
    assert "FOREIGN KEY" not in create_table
    assert "ENUM" not in create_table
    assert "DEFAULT" not in create_table
    assert create_index == f"CREATE INDEX {_INDEX} ON {_TABLE} (deal_id)"

    assert _mysql_statements(migration.downgrade) == [
        f"DROP INDEX {_INDEX} ON {_TABLE}",
        f"DROP TABLE {_TABLE}",
    ]


def test_downgrade_docstring_states_what_is_lost():
    """AC2: the migration docstring says downgrade loses every quotation and a later
    upgrade does not restore them."""
    doc = _load_migration().__doc__
    assert "Downgrade is lossy" in doc
    assert "every quotation" in doc
    assert "not restored" in doc


def test_model_matches_migration():
    """AC3: the table built from the model reflects like the migrated one: same column
    names in the same order, types, nullability and defaults, the same primary key and
    index and no foreign key; on MySQL the model's columns compile to the types of design
    3.1 and status is a plain VARCHAR(10), not an enum."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    model_engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _run(conn, migration.upgrade)
            migrated = _columns(conn, _TABLE)
            migrated_indexes = _indexes(conn, _TABLE)

        Base.metadata.create_all(model_engine, tables=[Quotation.__table__])
        with model_engine.connect() as conn:
            model = _columns(conn, _TABLE)
            model_indexes = _indexes(conn, _TABLE)
            inspector = sa.inspect(conn)
            assert inspector.get_pk_constraint(_TABLE)["constrained_columns"] == ["id"]
            assert inspector.get_foreign_keys(_TABLE) == []

        def shape(column):
            return (str(column["type"]), column["nullable"], column["default"])

        assert list(migrated) == list(model) == list(_COLUMNS)
        for name in _COLUMNS:
            assert shape(migrated[name]) == shape(model[name]), name
        assert migrated_indexes == model_indexes == {_INDEX: (["deal_id"], False)}
    finally:
        engine.dispose()
        model_engine.dispose()

    table = Quotation.__table__
    dialect = mysql.dialect()
    for name, (type_, nullable) in _COLUMNS.items():
        column = table.c[name]
        assert column.type.compile(dialect=dialect) == type_, name
        assert column.nullable is nullable, name
        assert column.server_default is None, name
        assert not column.foreign_keys, name
    assert not isinstance(table.c.status.type, sa.Enum)
    assert table.c.id.primary_key
    assert table.c.id.autoincrement is True


def test_model_round_trips_a_draft():
    """AC3: on the table built from the model a draft with only the required fields gets
    id 1, status draft, version 1 and validity 30 days, keeps its JSON items and decimal
    amounts, and leaves the issue fields NULL."""
    engine = sa.create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine, tables=[Quotation.__table__])
        items = [
            {
                "description": "Warehouse roof",
                "quantity": "420.00",
                "unit": "sqft",
                "unit_price": "18.50",
                "amount": "7770.00",
            }
        ]
        with Session(engine) as session:
            session.add(
                Quotation(
                    deal_id="d-1",
                    customer_name="Jason Lee",
                    items=items,
                    subtotal=Decimal("7770.00"),
                    discount=Decimal("0.00"),
                    tax_rate=Decimal("8.00"),
                    tax_amount=Decimal("621.60"),
                    total=Decimal("8391.60"),
                    created_by="u-1",
                )
            )
            session.flush()
            session.expire_all()

            row = session.execute(sa.select(Quotation)).scalar_one()
            assert row.id == 1
            assert row.status == "draft"
            assert row.version == 1
            assert row.validity_days == 30
            assert row.customer_company == ""
            assert row.customer_address == ""
            assert row.terms == ""
            assert row.items == items
            assert row.total == Decimal("8391.60")
            assert row.tax_rate == Decimal("8.00")
            assert isinstance(row.created_at, datetime)
            assert isinstance(row.updated_at, datetime)
            assert (
                row.seller,
                row.issue_date,
                row.valid_until,
                row.issued_by,
                row.issued_at,
            ) == (None, None, None, None, None)
    finally:
        engine.dispose()
