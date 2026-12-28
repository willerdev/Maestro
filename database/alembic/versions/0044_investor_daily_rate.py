"""Store an optional fixed daily rate on each Investor desk.

Revision ID: 0044_investor_daily_rate
Revises: 0043_device_app_versions
Create Date: 2026-12-26
"""

from alembic import op

revision = "0044_investor_daily_rate"
down_revision = "0043_device_app_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE investor_desks ADD COLUMN IF NOT EXISTS daily_rate_bps INTEGER NOT NULL DEFAULT 0")


def downgrade() -> None:
    op.execute("ALTER TABLE investor_desks DROP COLUMN IF EXISTS daily_rate_bps")
