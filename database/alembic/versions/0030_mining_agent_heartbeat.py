"""Agent token and live heartbeat metrics for registered mining servers."""

from alembic import op

revision = "0030_mining_agent_heartbeat"
down_revision = "0029_mining_user_servers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS agent_token VARCHAR(80) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS hostname VARCHAR(160) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS platform VARCHAR(160) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS cpu_model VARCHAR(160) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS cpu_cores INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS cpu_percent NUMERIC(8, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS ram_total_mb INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS ram_used_mb INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS ram_percent NUMERIC(8, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS disk_total_gb NUMERIC(12, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS disk_used_gb NUMERIC(12, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS hashrate NUMERIC(20, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS mining_active BOOLEAN NOT NULL DEFAULT FALSE")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS agent_version VARCHAR(40) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_user_servers ADD COLUMN IF NOT EXISTS last_seen TIMESTAMPTZ")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_mining_user_servers_agent_token ON mining_user_servers (agent_token) WHERE agent_token <> ''")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mining_user_servers_last_seen ON mining_user_servers (last_seen)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_mining_user_servers_last_seen")
    op.execute("DROP INDEX IF EXISTS uq_mining_user_servers_agent_token")
    for column in (
        "last_seen",
        "agent_version",
        "mining_active",
        "hashrate",
        "disk_used_gb",
        "disk_total_gb",
        "ram_percent",
        "ram_used_mb",
        "ram_total_mb",
        "cpu_percent",
        "cpu_cores",
        "cpu_model",
        "platform",
        "hostname",
        "agent_token",
    ):
        op.execute(f"ALTER TABLE mining_user_servers DROP COLUMN IF EXISTS {column}")
