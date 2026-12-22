"""Add Investor desk, daily results, and Qamar withdrawal requests.

Revision ID: 0037_investor_desk
Revises: 0036_user_notify_prefs
Create Date: 2026-12-22
"""

from alembic import op

revision = "0037_investor_desk"
down_revision = "0036_user_notify_prefs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS investor_desks (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id),
            user_id UUID NOT NULL UNIQUE REFERENCES users(id),
            status VARCHAR(24) NOT NULL DEFAULT 'draft',
            market_mode VARCHAR(16) NOT NULL DEFAULT 'real',
            consented_at TIMESTAMPTZ,
            broker_account_id UUID REFERENCES accounts(id),
            broker_ref VARCHAR(80) NOT NULL DEFAULT '',
            synthetic_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
            funded_amount NUMERIC(20, 8) NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_investor_desks_organization_id ON investor_desks (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_investor_desks_user_id ON investor_desks (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_investor_desks_broker_account_id ON investor_desks (broker_account_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS investor_day_results (
            id UUID PRIMARY KEY,
            desk_id UUID NOT NULL REFERENCES investor_desks(id),
            user_id UUID NOT NULL REFERENCES users(id),
            as_of DATE NOT NULL,
            realized_pnl NUMERIC(20, 8) NOT NULL DEFAULT 0,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            source VARCHAR(24) NOT NULL DEFAULT 'broker',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (desk_id, as_of)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_investor_day_results_desk_id ON investor_day_results (desk_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_investor_day_results_user_id ON investor_day_results (user_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS investor_withdrawals (
            id UUID PRIMARY KEY,
            desk_id UUID NOT NULL REFERENCES investor_desks(id),
            user_id UUID NOT NULL REFERENCES users(id),
            cycle_date DATE NOT NULL,
            gross NUMERIC(20, 8) NOT NULL,
            fee NUMERIC(20, 8) NOT NULL,
            net NUMERIC(20, 8) NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'requested',
            settlement_ref VARCHAR(80) NOT NULL DEFAULT '',
            wallet_transfer_id UUID REFERENCES asset_transfers(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            settled_at TIMESTAMPTZ,
            UNIQUE (desk_id, cycle_date)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_investor_withdrawals_desk_id ON investor_withdrawals (desk_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_investor_withdrawals_user_id ON investor_withdrawals (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS investor_withdrawals")
    op.execute("DROP TABLE IF EXISTS investor_day_results")
    op.execute("DROP TABLE IF EXISTS investor_desks")
