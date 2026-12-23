"""add deals.lost_reason, deals.lost_note and deals.lost_at

Revision ID: 024
Revises: 023
Create Date: 2026-12-23

Deal lost reason, columns only (docs/deal-lost-reason.md section 3 and
section 10 item 1):

- `deals.lost_reason` — String(20), nullable, no default. One of the reason
  codes kept in code (section 3.1), not a database enum, so a new reason needs
  no migration.
- `deals.lost_note` — String(300), nullable, no default.
- `deals.lost_at` — DateTime, nullable, no default; when the deal became lost,
  naive UTC like `won_at`. Indexed as `idx_deal_lost_at`.

Existing rows are not touched: old lost deals get their lost_at from the
data-only migration 025, which must wait until the rule that writes lost_at is
live.

Downgrade is lossy: it drops the index and the three columns, so every filled
lost reason, lost note and lost time is gone and is not restored by a later
upgrade (the status change follow-ups keep a copy of reason and note).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "024"
down_revision: Union[str, None] = "023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("deals", sa.Column("lost_reason", sa.String(20), nullable=True))
    op.add_column("deals", sa.Column("lost_note", sa.String(300), nullable=True))
    op.add_column("deals", sa.Column("lost_at", sa.DateTime(), nullable=True))
    op.create_index("idx_deal_lost_at", "deals", ["lost_at"])


def downgrade() -> None:
    op.drop_index("idx_deal_lost_at", table_name="deals")
    op.drop_column("deals", "lost_at")
    op.drop_column("deals", "lost_note")
    op.drop_column("deals", "lost_reason")
