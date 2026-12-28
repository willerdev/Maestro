"""Store a hashed phone PIN for sign-in on that device.

Revision ID: 0045_device_pins
Revises: 0044_push_notice_items
Create Date: 2026-12-28
"""

from alembic import op

revision = "0045_device_pins"
down_revision = "0044_push_notice_items"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.entities import DevicePin

    DevicePin.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    from app.models.entities import DevicePin

    DevicePin.__table__.drop(bind=op.get_bind(), checkfirst=True)
