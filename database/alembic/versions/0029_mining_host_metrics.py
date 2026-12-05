"""Store CPU, RAM, disk, and network snapshots on mining computers."""

from alembic import op

revision = "0029_mining_host_metrics"
down_revision = "0028_investment_close_window"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS hostname VARCHAR(120) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS platform VARCHAR(160) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS cpu_model VARCHAR(160) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS cpu_cores INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS cpu_percent NUMERIC(8, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS ram_total_mb INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS ram_used_mb INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS ram_percent NUMERIC(8, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS disk_total_gb NUMERIC(12, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS disk_used_gb NUMERIC(12, 2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS net_bytes_sent BIGINT NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS net_bytes_recv BIGINT NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE mining_computers ADD COLUMN IF NOT EXISTS metrics_at TIMESTAMPTZ")


def downgrade() -> None:
    for column in (
        "metrics_at",
        "net_bytes_recv",
        "net_bytes_sent",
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
    ):
        op.execute(f"ALTER TABLE mining_computers DROP COLUMN IF EXISTS {column}")
