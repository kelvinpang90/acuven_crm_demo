"""CRM-TASK-133 migration 025: backfill ``deals.lost_at`` for deals that were already lost.

The migration runs with Alembic's ``Operations`` against minimal ``deals`` and
``activities`` tables in in-memory SQLite; the MySQL statement is checked from an
offline (``as_sql``) run with the MySQL dialect.
"""

import importlib.util
import io
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_DEAL_SQL = (
    "SELECT id, status, lost_reason, lost_note, lost_at, created_at, updated_at, deleted_at"
    " FROM deals ORDER BY id"
)
_UPDATED_AT = "2026-12-20 09:00:00"

# id, status, lost_reason, lost_note, lost_at, created_at, deleted_at
_DEALS = [
    ("d-multi", "lost", None, None, None, "2026-10-01 08:00:00", None),
    ("d-reason", "lost", None, None, None, "2026-10-02 08:00:00", None),
    ("d-other-only", "lost", None, None, None, "2026-10-03 08:00:00", None),
    ("d-none", "lost", None, None, None, "2026-10-04 08:00:00", None),
    ("d-deleted", "lost", None, None, None, "2026-10-05 08:00:00", "2026-12-01 00:00:00"),
    ("d-has", "lost", "price", "Too dear", "2026-11-30 10:00:00", "2026-10-06 08:00:00", None),
    ("d-won", "won", None, None, None, "2026-10-07 08:00:00", None),
    ("d-lead", "lead", None, None, None, "2026-10-08 08:00:00", None),
]

# id, deal_id, type, content, created_at
_ACTIVITIES = [
    (
        "a1",
        "d-multi",
        "status change",
        "Deal status changed from lead to lost",
        "2026-11-01 08:00:00",
    ),
    (
        "a2",
        "d-multi",
        "status change",
        "Deal status changed from lost to following",
        "2026-11-05 08:00:00",
    ),
    (
        "a3",
        "d-multi",
        "status change",
        "Deal status changed from following to lost",
        "2026-11-10 08:00:00",
    ),
    (
        "a4",
        "d-multi",
        "status change",
        "Deal status changed from lead to lost",
        "2026-11-03 08:00:00",
    ),
    ("a5", "d-multi", "phone", "Called, no answer", "2026-11-20 08:00:00"),
    (
        "a6",
        "d-reason",
        "status change",
        "Deal status changed from negotiating to lost. Reason: price. Note: 20% dearer",
        "2026-11-12 08:00:00",
    ),
    (
        "a7",
        "d-other-only",
        "status change",
        "Deal status changed from lead to following",
        "2026-11-13 08:00:00",
    ),
    (
        "a8",
        "d-other-only",
        "other",
        "Deal status changed from following to lost",
        "2026-11-14 08:00:00",
    ),
    (
        "a9",
        "d-deleted",
        "status change",
        "Deal status changed from lead to lost",
        "2026-11-15 08:00:00",
    ),
    (
        "a10",
        "d-has",
        "status change",
        "Deal status changed from lead to lost",
        "2026-12-05 08:00:00",
    ),
    (
        "a11",
        "d-won",
        "status change",
        "Deal status changed from lead to lost",
        "2026-11-16 08:00:00",
    ),
    (
        "a12",
        "d-won",
        "status change",
        "Deal status changed from lost to won",
        "2026-11-17 08:00:00",
    ),
]

_EXPECTED_LOST_AT = {
    "d-multi": "2026-11-10 08:00:00",
    "d-reason": "2026-11-12 08:00:00",
    "d-other-only": "2026-10-03 08:00:00",
    "d-none": "2026-10-04 08:00:00",
    "d-deleted": "2026-11-15 08:00:00",
    "d-has": "2026-11-30 10:00:00",
    "d-won": None,
    "d-lead": None,
}


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_025", _VERSIONS / "025_backfill_deal_lost_at.py"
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


def _minimal_tables(conn) -> None:
    """deals and activities as far as 025 needs them, with the rows above."""
    metadata = sa.MetaData()
    sa.Table(
        "deals",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("lost_reason", sa.String(20), nullable=True),
        sa.Column("lost_note", sa.String(300), nullable=True),
        sa.Column("lost_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    sa.Table(
        "activities",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    metadata.create_all(conn)
    # Plain text inserts keep the stored datetimes as the literal strings, so the rows
    # read back with sa.text compare as strings.
    conn.execute(
        sa.text(
            "INSERT INTO deals (id, status, lost_reason, lost_note, lost_at, created_at,"
            " deleted_at, updated_at) VALUES (:id, :status, :lost_reason, :lost_note,"
            " :lost_at, :created_at, :deleted_at, :updated_at)"
        ),
        [
            dict(
                zip(
                    (
                        "id",
                        "status",
                        "lost_reason",
                        "lost_note",
                        "lost_at",
                        "created_at",
                        "deleted_at",
                    ),
                    row,
                ),
                updated_at=_UPDATED_AT,
            )
            for row in _DEALS
        ],
    )
    conn.execute(
        sa.text(
            "INSERT INTO activities (id, deal_id, type, content, created_at)"
            " VALUES (:id, :deal_id, :type, :content, :created_at)"
        ),
        [dict(zip(("id", "deal_id", "type", "content", "created_at"), row)) for row in _ACTIVITIES],
    )


def _deal_rows(conn) -> dict:
    return {row.id: row for row in conn.execute(sa.text(_DEAL_SQL))}


def _lost_ats(conn) -> dict:
    return {deal_id: row.lost_at for deal_id, row in _deal_rows(conn).items()}


def _upgraded(step=None):
    """Run upgrade (and an optional follow-up step) on fresh tables; return before and after rows."""
    migration = _load_migration()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _minimal_tables(conn)
            before = _deal_rows(conn)
            activities_before = conn.execute(sa.text("SELECT * FROM activities ORDER BY id")).all()
            _run(conn, migration.upgrade)
            if step is not None:
                _run(conn, getattr(migration, step))
            after = _deal_rows(conn)
            activities_after = conn.execute(sa.text("SELECT * FROM activities ORDER BY id")).all()
    finally:
        engine.dispose()
    assert activities_after == activities_before
    return before, after


def test_migration_revises_024():
    """AC1: migration 025 has revision 025 and down_revision 024."""
    migration = _load_migration()
    assert migration.revision == "025"
    assert migration.down_revision == "024"


def test_latest_matching_status_change_wins():
    """AC1: with several matching status change records the latest created_at is used,
    not the first, not the latest of another status change, not a later phone record."""
    _, after = _upgraded()
    assert after["d-multi"].lost_at == "2026-11-10 08:00:00"


def test_content_with_reason_and_note_still_matches():
    """AC1: a status change whose content goes on with '. Reason: ... Note: ...' matches."""
    _, after = _upgraded()
    assert after["d-reason"].lost_at == "2026-11-12 08:00:00"


def test_only_other_status_changes_falls_back_to_deal_created_at():
    """AC1: when the deal only has status changes to another status (and a matching text
    on a record that is not a status change) lost_at is the deal's created_at."""
    _, after = _upgraded()
    assert after["d-other-only"].lost_at == "2026-10-03 08:00:00"


def test_no_activities_falls_back_to_deal_created_at():
    """AC1: a lost deal with no activities at all gets the deal's created_at."""
    _, after = _upgraded()
    assert after["d-none"].lost_at == "2026-10-04 08:00:00"


def test_soft_deleted_lost_deal_is_backfilled():
    """AC1: a soft-deleted lost deal is backfilled too, and stays deleted."""
    before, after = _upgraded()
    assert after["d-deleted"].lost_at == "2026-11-15 08:00:00"
    assert after["d-deleted"].deleted_at == before["d-deleted"].deleted_at


def test_existing_lost_at_and_deals_not_lost_are_untouched():
    """AC2: a lost deal that already has lost_at keeps it even with a later matching record,
    and won or lead deals keep lost_at empty even with a matching record; their rows are
    unchanged as a whole."""
    before, after = _upgraded()
    for deal_id in ("d-has", "d-won", "d-lead"):
        assert after[deal_id] == before[deal_id], deal_id
    assert after["d-has"].lost_at == "2026-11-30 10:00:00"
    assert after["d-won"].lost_at is None
    assert after["d-lead"].lost_at is None


def test_only_lost_at_changes():
    """AC2: lost_reason, lost_note, updated_at and every other column stay as they were;
    only lost_at differs, and it is exactly the expected value per deal."""
    before, after = _upgraded()
    assert set(after) == set(before)
    for deal_id, row in after.items():
        old = before[deal_id]._asdict()
        new = row._asdict()
        assert new["updated_at"] == _UPDATED_AT, deal_id
        assert new["lost_reason"] == old["lost_reason"], deal_id
        assert new["lost_note"] == old["lost_note"], deal_id
        old.pop("lost_at")
        assert new.pop("lost_at") == _EXPECTED_LOST_AT[deal_id], deal_id
        assert new == old, deal_id


def test_running_again_gives_the_same_result():
    """AC1 and AC2: a second upgrade changes nothing."""
    _, once = _upgraded()
    _, twice = _upgraded("upgrade")
    assert twice == once


def test_downgrade_changes_nothing_and_docstring_says_why():
    """AC2: downgrade leaves every row as the upgrade left it, emits no statement on
    MySQL, and the migration docstring explains why it does nothing."""
    _, upgraded = _upgraded()
    _, downgraded = _upgraded("downgrade")
    assert downgraded == upgraded
    assert _mysql_statements(_load_migration().downgrade) == []
    doc = _load_migration().__doc__
    assert "Downgrade does nothing" in doc
    assert "cannot be told" in doc


def test_mysql_statement_updates_only_deals_lost_at():
    """AC1 and AC2: on MySQL upgrade is a single UPDATE of deals that sets only lost_at,
    from activities through a subquery, limited to lost deals without lost_at."""
    statements = _mysql_statements(_load_migration().upgrade)
    assert len(statements) == 1
    (statement,) = statements
    assert statement.startswith(
        "UPDATE deals SET lost_at = COALESCE((SELECT MAX(activities.created_at)"
    )
    assert statement.endswith("WHERE deals.status = 'lost' AND deals.lost_at IS NULL")
    # SET holds one assignment: lost_at = COALESCE(<subquery>, deals.created_at).
    assert statement.endswith(
        ", deals.created_at) WHERE deals.status = 'lost' AND deals.lost_at IS NULL"
    )
    assert statement.count("UPDATE") == 1
    assert "WHERE activities.deal_id = deals.id" in statement
    assert "activities.type = 'status change'" in statement
    for column in ("updated_at", "lost_reason", "lost_note", "deleted_at"):
        assert column not in statement, column
