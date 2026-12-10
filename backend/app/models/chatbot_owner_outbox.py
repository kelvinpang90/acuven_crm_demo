from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, SmallInteger, String
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ChatbotOwnerOutbox(Base):
    """An owner notification waiting to be sent to the chatbot (docs/chatbot-workbench.md 4.4).

    Written in the same transaction as the owner change; one row per visitor
    identity, holding exactly one of phone (normalised) or bsuid. The sender
    deletes the row once it is delivered or given up on. No foreign key:
    contacts are only soft-deleted. Times are naive UTC.
    """

    __tablename__ = "chatbot_owner_outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    contact_id: Mapped[str] = mapped_column(String(36), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    bsuid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    owner_ref: Mapped[str | None] = mapped_column(String(36), nullable=True)
    owner_set_at: Mapped[datetime] = mapped_column(
        DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=False
    )
    attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default="0"
    )
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_owner_outbox_next_attempt", "next_attempt_at"),)
