"""24-hour investment close window for returning funds to the USDT wallet."""

from alembic import op

revision = "0028_investment_close_window"
down_revision = "0027_investment_project"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS investment_closes_at TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS investment_closes_at")
