"""Hold contract yield until a manual pause ends.

Revision ID: 0047_contract_pause
Revises: 0046_pocket_bots
Create Date: 2026-12-29
"""

from alembic import op

revision = "0047_contract_pause"
down_revision = "0046_pocket_bots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE contract_stakes ADD COLUMN IF NOT EXISTS paused_until TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE contract_stakes DROP COLUMN IF EXISTS paused_until")
