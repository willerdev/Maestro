"""Remember the Maestro version each signed-in phone last reported.

Revision ID: 0043_device_app_versions
Revises: 0042_app_update_pushes
Create Date: 2026-12-25
"""

from alembic import op

revision = "0043_device_app_versions"
down_revision = "0042_app_update_pushes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.entities import DeviceAppVersion

    DeviceAppVersion.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    from app.models.entities import DeviceAppVersion

    DeviceAppVersion.__table__.drop(bind=op.get_bind(), checkfirst=True)
