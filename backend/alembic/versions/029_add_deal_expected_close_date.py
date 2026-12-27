"""add deals.expected_close_date

Revision ID: 029
Revises: 028
Create Date: 2026-12-27

Sales forecast, column only (docs/sales-forecast.md section 3):

- `deals.expected_close_date` — Date, nullable, no default. The close date the
  salesperson expects; NULL when not filled. Kept as it is once the deal is won
  or lost. Not indexed: forecast queries narrow by status and owner first, and
  both already have an index.

Existing rows are not touched: old deals stay NULL, no date is guessed for them.

Downgrade is lossy: it drops the column, so every filled expected close date is
gone and is not restored by a later upgrade.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "029"
down_revision: Union[str, None] = "028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("deals", sa.Column("expected_close_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("deals", "expected_close_date")
