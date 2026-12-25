"""Store Firebase device tokens for phone push notices.

Revision ID: 0041_device_push_tokens
Revises: 0040_rewards
Create Date: 2026-12-25
"""

from alembic import op

revision = "0041_device_push_tokens"
down_revision = "0040_rewards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.entities import DevicePushToken

    DevicePushToken.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    from app.models.entities import DevicePushToken

    DevicePushToken.__table__.drop(bind=op.get_bind(), checkfirst=True)
