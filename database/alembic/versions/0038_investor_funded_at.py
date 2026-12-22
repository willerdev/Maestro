"""Track when an Investor desk was funded so earning can start after 24 hours.

Revision ID: 0038_investor_funded_at
Revises: 0037_investor_desk
Create Date: 2026-12-22
"""

from alembic import op

revision = "0038_investor_funded_at"
down_revision = "0037_investor_desk"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE investor_desks ADD COLUMN IF NOT EXISTS funded_at TIMESTAMPTZ")
    op.execute(
        """
        UPDATE investor_desks
        SET funded_at = COALESCE(updated_at, consented_at, created_at)
        WHERE funded_amount > 0 AND funded_at IS NULL
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE investor_desks DROP COLUMN IF EXISTS funded_at")
