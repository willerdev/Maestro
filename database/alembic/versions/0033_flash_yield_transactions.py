"""Flash Yield simulated profit transactions + last_marked_value."""

from alembic import op

revision = "0033_flash_yield_transactions"
down_revision = "0032_flash_yield"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE flash_yield_positions
        ADD COLUMN IF NOT EXISTS last_marked_value NUMERIC(18, 8) NOT NULL DEFAULT 0
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS flash_yield_transactions (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id),
            user_id UUID NOT NULL REFERENCES users(id),
            position_id UUID NOT NULL REFERENCES flash_yield_positions(id),
            kind VARCHAR(24) NOT NULL DEFAULT 'profit',
            amount NUMERIC(18, 8) NOT NULL DEFAULT 0,
            balance_after NUMERIC(18, 8) NOT NULL DEFAULT 0,
            label VARCHAR(160) NOT NULL DEFAULT '',
            tx_hash VARCHAR(80) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_fy_tx_org ON flash_yield_transactions (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_fy_tx_user ON flash_yield_transactions (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_fy_tx_position ON flash_yield_transactions (position_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_fy_tx_kind ON flash_yield_transactions (kind)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_fy_tx_created ON flash_yield_transactions (created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS flash_yield_transactions")
    op.execute("ALTER TABLE flash_yield_positions DROP COLUMN IF EXISTS last_marked_value")
