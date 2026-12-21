"""Add per-login WhatsApp and trade alert preferences.

Revision ID: 0036_user_notify_prefs
Revises: 0035_flash_yield_manual_pause
Create Date: 2026-12-21
"""

from alembic import op

revision = "0036_user_notify_prefs"
down_revision = "0035_flash_yield_manual_pause"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_notify_prefs (
            user_id UUID PRIMARY KEY REFERENCES users(id),
            organization_id UUID NOT NULL REFERENCES organizations(id),
            phone VARCHAR(32) NOT NULL DEFAULT '',
            whatsapp_alerts BOOLEAN NOT NULL DEFAULT FALSE,
            trade_alerts BOOLEAN NOT NULL DEFAULT FALSE,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_notify_prefs_organization_id ON user_notify_prefs (organization_id)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_user_notify_prefs_organization_id")
    op.execute("DROP TABLE IF EXISTS user_notify_prefs")
