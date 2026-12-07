"""Flash Yield USDT positions (7h double, non-uniform growth)."""

from alembic import op

revision = "0032_flash_yield"
down_revision = "0031_mining_agent_command"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS flash_yield_positions (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id),
            user_id UUID NOT NULL REFERENCES users(id),
            transfer_id UUID REFERENCES asset_transfers(id),
            principal NUMERIC(18, 8) NOT NULL,
            currency VARCHAR(20) NOT NULL DEFAULT 'usdttrc20',
            curve_seed BIGINT NOT NULL DEFAULT 0,
            status VARCHAR(24) NOT NULL DEFAULT 'open',
            started_at TIMESTAMPTZ NOT NULL,
            ends_at TIMESTAMPTZ NOT NULL,
            closed_at TIMESTAMPTZ,
            payout_amount NUMERIC(18, 8) NOT NULL DEFAULT 0,
            last_roi_notified INTEGER NOT NULL DEFAULT 0,
            note VARCHAR(300) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_flash_yield_org ON flash_yield_positions (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_flash_yield_user ON flash_yield_positions (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_flash_yield_status ON flash_yield_positions (status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS flash_yield_positions")
