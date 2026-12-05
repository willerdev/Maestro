"""Pending remote command for mining agents (e.g. restart)."""

from alembic import op

revision = "0031_mining_agent_command"
down_revision = "0030_mining_agent_heartbeat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS agent_command VARCHAR(40) NOT NULL DEFAULT ''")


def downgrade() -> None:
    op.execute("ALTER TABLE mining_user_servers DROP COLUMN IF EXISTS agent_command")
