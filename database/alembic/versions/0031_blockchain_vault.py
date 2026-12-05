"""Indexed MinimumDepositVault transactions and sync checkpoint."""

from alembic import op

revision = "0031_blockchain_vault"
down_revision = "0030_mining_agent_heartbeat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS blockchain_transactions (
            id UUID PRIMARY KEY,
            organization_id UUID REFERENCES organizations(id),
            user_id UUID REFERENCES users(id),
            wallet_address VARCHAR(64) NOT NULL DEFAULT '',
            contract_address VARCHAR(64) NOT NULL DEFAULT '',
            token_address VARCHAR(64) NOT NULL DEFAULT '',
            tx_hash VARCHAR(80) NOT NULL DEFAULT '',
            block_number BIGINT NOT NULL DEFAULT 0,
            log_index INTEGER NOT NULL DEFAULT 0,
            event_type VARCHAR(40) NOT NULL DEFAULT '',
            amount_atomic BIGINT NOT NULL DEFAULT 0,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            confirmations INTEGER NOT NULL DEFAULT 0,
            raw TEXT NOT NULL DEFAULT '',
            occurred_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_blockchain_tx_hash_log UNIQUE (tx_hash, log_index)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_blockchain_transactions_wallet ON blockchain_transactions (wallet_address)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_blockchain_transactions_contract ON blockchain_transactions (contract_address)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_blockchain_transactions_event ON blockchain_transactions (event_type)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_blockchain_transactions_status ON blockchain_transactions (status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_blockchain_transactions_block ON blockchain_transactions (block_number)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS vault_sync_state (
            contract_address VARCHAR(64) PRIMARY KEY,
            last_block BIGINT NOT NULL DEFAULT 0,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS vault_sync_state")
    op.execute("DROP TABLE IF EXISTS blockchain_transactions")
