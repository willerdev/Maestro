"""Store Pocket Option strategy bot settings and state.

Revision ID: 0046_pocket_bots
Revises: 0045_device_pins
Create Date: 2026-12-28
"""

from alembic import op

revision = "0046_pocket_bots"
down_revision = "0045_device_pins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.entities import PocketBot

    PocketBot.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    from app.models.entities import PocketBot

    PocketBot.__table__.drop(bind=op.get_bind(), checkfirst=True)
