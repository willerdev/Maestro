"""Allow a per-desk Investor daily rate override.

Revision ID: 0048_investor_daily_rate
Revises: 0047_contract_pause
Create Date: 2026-12-30
"""

from alembic import op

revision = "0048_investor_daily_rate"
down_revision = "0047_contract_pause"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE investor_desks ADD COLUMN IF NOT EXISTS daily_rate NUMERIC(8, 4)")


def downgrade() -> None:
    op.execute("ALTER TABLE investor_desks DROP COLUMN IF EXISTS daily_rate")
