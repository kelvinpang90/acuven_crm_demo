"""add projects.deal_id with the unique index idx_project_deal_id

Revision ID: 027
Revises: 026
Create Date: 2026-12-26

Won deal to project, column and index only (docs/won-deal-to-project.md
section 3):

- `projects.deal_id` — String(36), nullable, no default: the won deal the
  project was created from. NULL for projects built by hand and for every
  project that existed before this migration.
- Unique index `idx_project_deal_id` on `deal_id`, so one deal has at most one
  project; NULL is not a value, so any number of projects may have no deal.
- No foreign key, like the rest of this table and the other tables.

Existing rows are not touched: every existing project keeps its values and gets
deal_id NULL.

Downgrade is lossy: it drops the index and then the column, so every link from a
project to its deal is gone and is not restored by a later upgrade; the projects
themselves stay.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "027"
down_revision: Union[str, None] = "026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("deal_id", sa.String(36), nullable=True))
    op.create_index("idx_project_deal_id", "projects", ["deal_id"], unique=True)


def downgrade() -> None:
    op.drop_index("idx_project_deal_id", table_name="projects")
    op.drop_column("projects", "deal_id")
