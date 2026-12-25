"""drop contacts.reply_claimed_by and contacts.reply_claimed_until

Revision ID: 026
Revises: 025
Create Date: 2026-12-25

Conversation claim is gone (docs/chatbot-workbench.md sections 7 step 2, 8 and
18 item 9). CRM-TASK-122 already stopped mapping both columns; this drops them.
Neither has an index or foreign key, so nothing else changes.

Downgrade is lossy: it adds both columns back as migration 019 defined them
(string 36 nullable, DateTime nullable, no foreign key, no index), but every row
comes back NULL in both; the claim values are not restored.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "026"
down_revision: Union[str, None] = "025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("contacts", "reply_claimed_until")
    op.drop_column("contacts", "reply_claimed_by")


def downgrade() -> None:
    op.add_column("contacts", sa.Column("reply_claimed_by", sa.String(36), nullable=True))
    op.add_column("contacts", sa.Column("reply_claimed_until", sa.DateTime(), nullable=True))
