"""backfill deals.lost_at for deals that were already lost

Revision ID: 025
Revises: 024
Create Date: 2026-12-23

Data only (docs/deal-lost-reason.md section 3, old data, and section 10
item 5): every deal whose status is lost and whose lost_at is empty,
soft-deleted ones included, gets lost_at set to the latest created_at among
its `status change` activities whose content matches
`% changed from % to lost%` (so a trailing `. Reason: ...` still matches), or
to the deal's own created_at when there is none.

One UPDATE with a correlated subquery, valid on MySQL and SQLite. It sets only
lost_at: lost_reason and lost_note stay empty (shown as not filled), and
updated_at is not touched. Deals that already have lost_at, and deals that are
not lost, are left alone, so running it again changes nothing.

It must run after CRM-TASK-132 (new lost deals record lost_at themselves) and
CRM-TASK-134 (the API rejects wrongly cased statuses) are live; then one
backfill is enough.

Downgrade does nothing: after the upgrade a backfilled lost_at cannot be told
apart from one written by the application, so clearing lost_at would also wipe
real lost times, and an old deal without lost_at is not a state worth
restoring.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "025"
down_revision: Union[str, None] = "024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE deals SET lost_at = COALESCE("
            "(SELECT MAX(activities.created_at) FROM activities"
            " WHERE activities.deal_id = deals.id"
            " AND activities.type = 'status change'"
            " AND activities.content LIKE '% changed from % to lost%'),"
            " deals.created_at)"
            " WHERE deals.status = 'lost' AND deals.lost_at IS NULL"
        )
    )


def downgrade() -> None:
    pass
