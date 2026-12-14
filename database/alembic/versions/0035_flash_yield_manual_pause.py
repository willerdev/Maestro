"""Add Flash Yield manual pause columns.

Revision ID: 0035_flash_yield_manual_pause
Revises: 0034_flash_yield_view
Create Date: 2026-12-14
"""

from alembic import op

revision = "0035_flash_yield_manual_pause"
down_revision = "0034_flash_yield_view"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS paused_from TIMESTAMPTZ")
    op.execute("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS paused_until TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE flash_yield_positions DROP COLUMN IF EXISTS paused_until")
    op.execute("ALTER TABLE flash_yield_positions DROP COLUMN IF EXISTS paused_from")
