"""Per-user WhatsApp update prefs and support tickets."""

from alembic import op

revision = "0032_whatsapp_prefs_support"
down_revision = "0031_mining_agent_command"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_whatsapp_prefs (
            user_id UUID PRIMARY KEY REFERENCES users(id),
            organization_id UUID NOT NULL REFERENCES organizations(id),
            phone VARCHAR(32) NOT NULL DEFAULT '',
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            pref_logins BOOLEAN NOT NULL DEFAULT FALSE,
            pref_deposits BOOLEAN NOT NULL DEFAULT TRUE,
            pref_withdrawals BOOLEAN NOT NULL DEFAULT TRUE,
            pref_fees BOOLEAN NOT NULL DEFAULT TRUE,
            pref_contracts BOOLEAN NOT NULL DEFAULT TRUE,
            pref_mining BOOLEAN NOT NULL DEFAULT TRUE,
            pref_conversions BOOLEAN NOT NULL DEFAULT TRUE,
            pref_support BOOLEAN NOT NULL DEFAULT TRUE,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_whatsapp_prefs_org ON user_whatsapp_prefs (organization_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS support_tickets (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id),
            user_id UUID NOT NULL REFERENCES users(id),
            subject VARCHAR(160) NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            status VARCHAR(24) NOT NULL DEFAULT 'open',
            admin_reply TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_support_tickets_org ON support_tickets (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_support_tickets_user ON support_tickets (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_support_tickets_status ON support_tickets (status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS support_tickets")
    op.execute("DROP TABLE IF EXISTS user_whatsapp_prefs")
