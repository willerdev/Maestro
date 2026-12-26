"""Remember each phone notice item so an unchanged item is not pushed again.

Revision ID: 0044_push_notice_items
Revises: 0043_device_app_versions
Create Date: 2026-12-26
"""

from alembic import op

revision = "0044_push_notice_items"
down_revision = "0043_device_app_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.entities import PushNoticeItem

    PushNoticeItem.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    from app.models.entities import PushNoticeItem

    PushNoticeItem.__table__.drop(bind=op.get_bind(), checkfirst=True)
