"""add the quotations table with the index idx_quotation_deal_id

Revision ID: 028
Revises: 027
Create Date: 2026-12-26

Quotations made in the CRM, table only (docs/quotation.md section 3.1):

- `quotations` — one row per quotation. `id` is an integer auto-increment
  primary key and is also the quotation number (`CQ-` plus at least five
  digits). `deal_id` is the deal it belongs to, a plain String(36) without a
  foreign key, like the other tables, indexed by `idx_quotation_deal_id`.
- `status` is a plain String(10) (`draft` or `issued`), not a database enum.
- Amounts are DECIMAL(15,2), the tax rate DECIMAL(5,2); `items` and `seller`
  are JSON.
- Only `seller`, `issue_date`, `valid_until`, `issued_by` and `issued_at` may
  be NULL; they are filled when the quotation is issued.

No existing table or row is touched.

Downgrade is lossy: it drops the index and then the table, so every quotation,
draft and issued alike, is lost and is not restored by a later upgrade.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "028"
down_revision: Union[str, None] = "027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "quotations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("deal_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("customer_name", sa.String(100), nullable=False),
        sa.Column("customer_company", sa.String(200), nullable=False),
        sa.Column("customer_address", sa.String(300), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("subtotal", sa.DECIMAL(15, 2), nullable=False),
        sa.Column("discount", sa.DECIMAL(15, 2), nullable=False),
        sa.Column("tax_rate", sa.DECIMAL(5, 2), nullable=False),
        sa.Column("tax_amount", sa.DECIMAL(15, 2), nullable=False),
        sa.Column("total", sa.DECIMAL(15, 2), nullable=False),
        sa.Column("terms", sa.Text(), nullable=False),
        sa.Column("validity_days", sa.Integer(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("seller", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("issued_by", sa.String(36), nullable=True),
        sa.Column("issued_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_quotation_deal_id", "quotations", ["deal_id"])


def downgrade() -> None:
    op.drop_index("idx_quotation_deal_id", table_name="quotations")
    op.drop_table("quotations")
