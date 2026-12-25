"""Remember which app version was already announced by phone push.

Revision ID: 0042_app_update_pushes
Revises: 0041_device_push_tokens
Create Date: 2026-12-25
"""

from alembic import op

revision = "0042_app_update_pushes"
down_revision = "0041_device_push_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.entities import AppUpdatePush

    AppUpdatePush.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    from app.models.entities import AppUpdatePush

    AppUpdatePush.__table__.drop(bind=op.get_bind(), checkfirst=True)
