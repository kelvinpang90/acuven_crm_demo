"""add contacts.owner_set_at and the chatbot_owner_outbox table

Revision ID: 023
Revises: 022
Create Date: 2026-12-10

Phase 4, item 2 of the chatbot link (docs/chatbot-workbench.md sections 4.1,
4.4, 8 and 17 item 3):

- `contacts.owner_set_at` — when the contact's owner was last set, naive UTC
  to the millisecond (DATETIME(3) on MySQL, plain DateTime elsewhere),
  nullable. Every contact, soft-deleted ones included, is backfilled with one
  moment: UTC now taken in Python when the migration runs, cut to the
  millisecond.
- `chatbot_owner_outbox` — owner notifications waiting to be sent to the
  chatbot, one row per visitor identity. No foreign keys (contacts are only
  soft-deleted); `next_attempt_at` is indexed for the sender's polling.

Downgrade is lossy: it drops the table and the column, so every owner set time
and every notification not yet sent is lost, and a later upgrade backfills all
contacts with the moment of that upgrade instead.
"""

from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "023"
down_revision: Union[str, None] = "022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _millisecond_datetime() -> sa.types.TypeEngine:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql")


def _now_to_millisecond() -> datetime:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


def upgrade() -> None:
    op.add_column("contacts", sa.Column("owner_set_at", _millisecond_datetime(), nullable=True))
    op.execute(
        sa.text("UPDATE contacts SET owner_set_at = :now").bindparams(
            sa.bindparam("now", _now_to_millisecond(), type_=sa.DateTime())
        )
    )
    op.create_table(
        "chatbot_owner_outbox",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("contact_id", sa.String(36), nullable=False),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("bsuid", sa.String(128), nullable=True),
        sa.Column("owner_ref", sa.String(36), nullable=True),
        sa.Column("owner_set_at", _millisecond_datetime(), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=False),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "idx_owner_outbox_next_attempt", "chatbot_owner_outbox", ["next_attempt_at"]
    )


def downgrade() -> None:
    op.drop_index("idx_owner_outbox_next_attempt", table_name="chatbot_owner_outbox")
    op.drop_table("chatbot_owner_outbox")
    op.drop_column("contacts", "owner_set_at")
