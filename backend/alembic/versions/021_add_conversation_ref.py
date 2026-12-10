"""add conversation ref to messages and contacts, workbench and phone authors

Revision ID: 021
Revises: 020
Create Date: 2026-12-10

Phase 4 of the chatbot link (docs/chatbot-workbench.md, sections 3.2, 3.3, 8
and 16 items 1 and 2):

- `messages.conversation_ref` (string 64, nullable, indexed) — the chatbot's
  conversation id the message belongs to; the chatbot deletes copies by it.
- `messages.author_kind` gains `workbench` (a reply from the chatbot
  workbench) and `phone` (a reply from the WhatsApp phone app).
- `contacts.wa_conversation_ref` (string 64, nullable, no index) — the
  conversation id of the latest event for the contact.

No foreign keys. Upgrade doesn't touch existing rows; the new columns are NULL.

Downgrade is lossy: rows whose author_kind is `workbench` or `phone` become
`agent` before the allowed values are narrowed back (MySQL in strict mode
refuses to narrow an enum while rows still hold a removed value), and they
are not restored by a later upgrade.

The author_kind change runs in batch mode so it works on MySQL (ALTER ...
MODIFY) and on SQLite (table copy) alike.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "021"
down_revision: Union[str, None] = "020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_AUTHOR_KINDS = ("customer", "ai", "console", "agent")
_NEW_AUTHOR_KINDS = _OLD_AUTHOR_KINDS + ("workbench", "phone")


def _author_kind(values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name="message_author_kind")


def upgrade() -> None:
    # Before the new index exists, so the SQLite table copy has less to carry.
    with op.batch_alter_table("messages") as batch_op:
        batch_op.alter_column(
            "author_kind",
            existing_type=_author_kind(_OLD_AUTHOR_KINDS),
            type_=_author_kind(_NEW_AUTHOR_KINDS),
            existing_nullable=True,
        )
    op.add_column("messages", sa.Column("conversation_ref", sa.String(64), nullable=True))
    op.create_index("idx_msg_conversation_ref", "messages", ["conversation_ref"])
    op.add_column("contacts", sa.Column("wa_conversation_ref", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("contacts", "wa_conversation_ref")
    op.drop_index("idx_msg_conversation_ref", table_name="messages")
    op.drop_column("messages", "conversation_ref")
    op.execute(
        sa.text(
            "UPDATE messages SET author_kind = 'agent' WHERE author_kind IN ('workbench', 'phone')"
        )
    )
    with op.batch_alter_table("messages") as batch_op:
        batch_op.alter_column(
            "author_kind",
            existing_type=_author_kind(_NEW_AUTHOR_KINDS),
            type_=_author_kind(_OLD_AUTHOR_KINDS),
            existing_nullable=True,
        )
