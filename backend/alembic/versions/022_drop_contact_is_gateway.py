"""drop contacts.is_gateway

Revision ID: 022
Revises: 021
Create Date: 2026-12-10

The shared WhatsApp gateway is gone, so the column no longer means anything
(docs/chatbot-replies.md sections 8, 9 and 14 item 12). CRM-TASK-019 already
stopped mapping it; this drops the column and its index.

Downgrade is lossy: it recreates the column (boolean, not null, database
default false) and its index, but every row comes back false; values that
were true are not restored.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "022"
down_revision: Union[str, None] = "021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Index first: SQLite refuses to drop an indexed column.
    op.drop_index("idx_contacts_is_gateway", table_name="contacts")
    op.drop_column("contacts", "is_gateway")


def downgrade() -> None:
    op.add_column(
        "contacts",
        sa.Column("is_gateway", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("idx_contacts_is_gateway", "contacts", ["is_gateway"])
