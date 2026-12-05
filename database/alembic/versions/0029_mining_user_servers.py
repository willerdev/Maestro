"""User-registered mining servers with IP, specs, and expiry."""

from alembic import op

revision = "0029_mining_user_servers"
down_revision = "0028_investment_close_window"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS mining_user_servers (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id),
            user_id UUID NOT NULL REFERENCES users(id),
            account_id UUID REFERENCES accounts(id),
            label VARCHAR(160) NOT NULL DEFAULT '',
            ip_address VARCHAR(120) NOT NULL,
            specs VARCHAR(400) NOT NULL DEFAULT '',
            expires_at TIMESTAMPTZ NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'active',
            note VARCHAR(240) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_mining_user_servers_organization_id ON mining_user_servers (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mining_user_servers_user_id ON mining_user_servers (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mining_user_servers_expires_at ON mining_user_servers (expires_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mining_user_servers_status ON mining_user_servers (status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mining_user_servers")
