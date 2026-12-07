"""Add per-user Flash Yield view privilege.

Revision ID: 0034_flash_yield_view
Revises: 0033_flash_yield_transactions
Create Date: 2026-12-07
"""

from alembic import op

revision = "0034_flash_yield_view"
down_revision = "0033_flash_yield_transactions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS flash_yield_view BOOLEAN NOT NULL DEFAULT FALSE")
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_flash_yield_view ON users (flash_yield_view)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_users_flash_yield_view")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS flash_yield_view")
