"""CRM-TASK-101 migration and model coverage for ``messages.conversation_ref``, the
``workbench`` and ``phone`` values of ``messages.author_kind`` and
``contacts.wa_conversation_ref``.

The migration runs with Alembic's ``Operations`` against minimal ``messages`` (id,
author_kind) and ``contacts`` (id) tables in in-memory SQLite; the MySQL statements are
checked from an offline (``as_sql``) run with the MySQL dialect.
"""

import importlib.util
import io
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.orm import Session

from app.database import Base
from app.models.contact import Contact
from app.models.message import Message

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_OLD_KINDS = ("customer", "ai", "console", "agent")
_NEW_KINDS = _OLD_KINDS + ("workbench", "phone")


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_021", _VERSIONS / "021_add_conversation_ref.py"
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


def _columns(conn, table):
    return {column["name"]: column for column in sa.inspect(conn).get_columns(table)}


def _shape(column):
    return (str(column["type"]), column["nullable"], column["default"])


def _minimal_tables(conn):
    metadata = sa.MetaData()
    sa.Table(
        "messages",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("author_kind", sa.Enum(*_OLD_KINDS, name="message_author_kind")),
    )
    sa.Table("contacts", metadata, sa.Column("id", sa.String(36), primary_key=True))
    metadata.create_all(conn)
    conn.execute(
        sa.text(
            "INSERT INTO messages (id, author_kind) VALUES ('m-agent', 'agent'), ('m-none', NULL)"
        )
    )
    conn.execute(sa.text("INSERT INTO contacts (id) VALUES ('c-1')"))


def test_migration_revises_020():
    """AC3: migration 021 has down_revision 020."""
    migration = _load_migration()
    assert migration.revision == "021"
    assert migration.down_revision == "020"


def test_upgrade_adds_columns_and_index_then_downgrade_removes_them():
    """AC1, AC2 and AC3: upgrade adds both columns (String(64), nullable, no foreign key)
    and the conversation_ref index, leaves existing rows NULL and lets author_kind hold
    workbench and phone; downgrade turns those two into agent and removes the columns and
    the index, back to the 020 shape with the rows kept."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_tables(conn)

            _run(conn, migration.upgrade)

            messages = _columns(conn, "messages")
            contacts = _columns(conn, "contacts")
            assert set(messages) == {"id", "author_kind", "conversation_ref"}
            assert set(contacts) == {"id", "wa_conversation_ref"}
            assert str(messages["conversation_ref"]["type"]) == "VARCHAR(64)"
            assert str(contacts["wa_conversation_ref"]["type"]) == "VARCHAR(64)"
            assert messages["conversation_ref"]["nullable"] is True
            assert contacts["wa_conversation_ref"]["nullable"] is True
            inspector = sa.inspect(conn)
            assert inspector.get_foreign_keys("messages") == []
            assert inspector.get_foreign_keys("contacts") == []
            assert [
                (index["name"], index["column_names"], bool(index["unique"]))
                for index in inspector.get_indexes("messages")
            ] == [("idx_msg_conversation_ref", ["conversation_ref"], False)]
            assert inspector.get_indexes("contacts") == []

            rows = conn.execute(
                sa.text("SELECT id, author_kind, conversation_ref FROM messages ORDER BY id")
            ).all()
            assert [tuple(row) for row in rows] == [
                ("m-agent", "agent", None),
                ("m-none", None, None),
            ]
            assert conn.execute(sa.text("SELECT wa_conversation_ref FROM contacts")).all() == [
                (None,)
            ]

            conn.execute(
                sa.text(
                    "INSERT INTO messages (id, author_kind, conversation_ref)"
                    " VALUES ('m-wb', 'workbench', '501'), ('m-ph', 'phone', '501')"
                )
            )

            _run(conn, migration.downgrade)

            downgraded = _columns(conn, "messages")
            assert set(downgraded) == {"id", "author_kind"}
            # Back to the 020 shape: SQLite sizes the enum VARCHAR to its longest value.
            assert str(downgraded["author_kind"]["type"]) == "VARCHAR(8)"
            assert set(_columns(conn, "contacts")) == {"id"}
            assert sa.inspect(conn).get_indexes("messages") == []
            rows = conn.execute(sa.text("SELECT id, author_kind FROM messages ORDER BY id")).all()
            assert [tuple(row) for row in rows] == [
                ("m-agent", "agent"),
                ("m-none", None),
                ("m-ph", "agent"),
                ("m-wb", "agent"),
            ]
            assert conn.execute(sa.text("SELECT id FROM contacts")).all() == [("c-1",)]
    finally:
        engine.dispose()


def test_upgraded_columns_reflect_like_the_model():
    """AC2 and AC4: after upgrade, author_kind, conversation_ref and wa_conversation_ref
    reflect on SQLite exactly as the tables built from the models (type, nullable,
    default)."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    model_engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_tables(conn)
            _run(conn, migration.upgrade)
            migrated_messages = _columns(conn, "messages")
            migrated_contacts = _columns(conn, "contacts")

        Base.metadata.create_all(model_engine, tables=[Contact.__table__, Message.__table__])
        with model_engine.connect() as conn:
            model_messages = _columns(conn, "messages")
            model_contacts = _columns(conn, "contacts")

        for name in ("author_kind", "conversation_ref"):
            assert _shape(migrated_messages[name]) == _shape(model_messages[name]), name
        assert _shape(migrated_contacts["wa_conversation_ref"]) == _shape(
            model_contacts["wa_conversation_ref"]
        )
    finally:
        engine.dispose()
        model_engine.dispose()


def _enum_sql(values) -> str:
    return "ENUM(" + ",".join(f"'{value}'" for value in values) + ")"


def test_mysql_upgrade_widens_author_kind_to_six_values():
    """AC2: on MySQL the upgrade modifies author_kind to exactly the six values, still
    nullable, and adds the two columns and the index."""
    sql = _mysql_sql(_load_migration().upgrade)
    assert f"MODIFY author_kind {_enum_sql(_NEW_KINDS)} NULL" in sql
    assert "ADD COLUMN conversation_ref VARCHAR(64)" in sql
    assert "CREATE INDEX idx_msg_conversation_ref ON messages (conversation_ref)" in sql
    assert "ADD COLUMN wa_conversation_ref VARCHAR(64)" in sql


def test_mysql_downgrade_moves_new_kinds_to_agent_before_narrowing():
    """AC3: on MySQL the downgrade rewrites workbench and phone to agent before it narrows
    author_kind back to the four values."""
    sql = _mysql_sql(_load_migration().downgrade)
    update = sql.index(
        "UPDATE messages SET author_kind = 'agent' WHERE author_kind IN ('workbench', 'phone')"
    )
    narrow = sql.index(f"MODIFY author_kind {_enum_sql(_OLD_KINDS)} NULL")
    assert update < narrow
    assert "DROP INDEX idx_msg_conversation_ref ON messages" in sql
    assert "DROP COLUMN conversation_ref" in sql
    assert "DROP COLUMN wa_conversation_ref" in sql


def test_model_matches_migration_columns():
    """AC1, AC2 and AC4: the models declare the columns as the migration adds them: String(64),
    nullable, no foreign keys; conversation_ref indexed, wa_conversation_ref not; author_kind
    allows the six values."""
    messages = Message.__table__.c
    contacts = Contact.__table__.c
    for column in (messages.conversation_ref, contacts.wa_conversation_ref):
        assert isinstance(column.type, sa.String)
        assert column.type.length == 64
        assert column.nullable is True
        assert not column.foreign_keys
    assert list(messages.author_kind.type.enums) == list(_NEW_KINDS)
    assert messages.author_kind.nullable is True
    message_indexes = {
        index.name: [column.name for column in index.columns] for index in Message.__table__.indexes
    }
    assert message_indexes["idx_msg_conversation_ref"] == ["conversation_ref"]
    contact_indexed = {
        column.name for index in Contact.__table__.indexes for column in index.columns
    }
    assert "wa_conversation_ref" not in contact_indexed


def test_model_reads_back_conversation_ref_and_new_kinds():
    """AC4: tables built from the models store a message with a conversation ref and each
    new author kind, and a contact with its latest conversation ref, and read them back."""
    engine = sa.create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine, tables=[Contact.__table__, Message.__table__])
        with Session(engine) as session:
            session.add(Contact(id="c-1", name="C1", wa_conversation_ref="501"))
            for kind in ("workbench", "phone"):
                session.add(
                    Message(
                        id=f"m-{kind}",
                        contact_id="c-1",
                        channel="whatsapp",
                        direction="outbound",
                        sender_id="ai_chatbot_demo",
                        recipient_id="60123456789",
                        body="hello",
                        author_kind=kind,
                        conversation_ref="501",
                    )
                )
            session.flush()
            session.expire_all()

            contact = session.get(Contact, "c-1")
            assert contact.wa_conversation_ref == "501"
            stored = session.execute(
                sa.select(Message.id, Message.author_kind, Message.conversation_ref).order_by(
                    Message.id
                )
            ).all()
            assert [tuple(row) for row in stored] == [
                ("m-phone", "phone", "501"),
                ("m-workbench", "workbench", "501"),
            ]
            plain = Message(
                id="m-plain",
                channel="email",
                direction="inbound",
                sender_id="a",
                recipient_id="b",
                body="x",
            )
            session.add(plain)
            session.flush()
            session.expire_all()
            assert session.get(Message, "m-plain").conversation_ref is None
    finally:
        engine.dispose()
