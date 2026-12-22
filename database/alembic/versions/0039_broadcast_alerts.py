"""Add organization-wide in-app broadcast alerts.

Revision ID: 0039_broadcast_alerts
Revises: 0038_investor_funded_at
Create Date: 2026-12-22
"""

from alembic import op

revision = "0039_broadcast_alerts"
down_revision = "0038_investor_funded_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS broadcast_alerts (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id),
            title VARCHAR(200) NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            active BOOLEAN NOT NULL DEFAULT TRUE,
            created_by UUID REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            cleared_at TIMESTAMPTZ
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_broadcast_alerts_organization_id ON broadcast_alerts (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_broadcast_alerts_active ON broadcast_alerts (active)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS broadcast_alerts")
