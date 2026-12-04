"""Per-user Investment project / Options flag for 10% daily wallet ROI."""

from alembic import op

revision = "0027_investment_project"
down_revision = "0026_mining_computers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS investment_project BOOLEAN NOT NULL DEFAULT FALSE")
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_investment_project ON users (investment_project)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_users_investment_project")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS investment_project")
