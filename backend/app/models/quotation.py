from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DECIMAL, JSON, Date, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Quotation(Base):
    """A quotation made in the CRM for one deal (docs/quotation.md 3.1).

    ``id`` is also the quotation number (``CQ-00012``). ``deal_id`` is a plain
    string without a foreign key, indexed by ``idx_quotation_deal_id``.
    ``status`` is a plain string, ``draft`` or ``issued``. The customer fields
    and ``seller`` are copies taken when the quotation is built and issued.
    ``seller``, ``issue_date``, ``valid_until``, ``issued_by`` and
    ``issued_at`` stay NULL until it is issued.
    """

    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deal_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_company: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    customer_address: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    items: Mapped[list] = mapped_column(JSON, nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(DECIMAL(15, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(DECIMAL(15, 2), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(DECIMAL(5, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(DECIMAL(15, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(DECIMAL(15, 2), nullable=False)
    terms: Mapped[str] = mapped_column(Text, nullable=False, default="")
    validity_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    seller: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    issued_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    __table_args__ = (Index("idx_quotation_deal_id", "deal_id"),)
