"""Add Maestro Rewards tables and the append-only points ledger.

Revision ID: 0040_rewards
Revises: 0039_broadcast_alerts
Create Date: 2026-12-23

Only adds tables. No existing table is altered, so the downgrade removes rewards data and nothing else.
"""

from alembic import op

revision = "0040_rewards"
down_revision = "0039_broadcast_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.reward_entities import LEDGER_GUARD_SQL, REWARD_TABLES

    bind = op.get_bind()
    # A fresh database already has these from 0001, which creates the current metadata.
    for model in REWARD_TABLES:
        model.__table__.create(bind=bind, checkfirst=True)
    if bind.dialect.name == "postgresql":
        for statement in LEDGER_GUARD_SQL:
            op.execute(statement)


def downgrade() -> None:
    from app.models.reward_entities import REWARD_TABLES

    bind = op.get_bind()
    for model in reversed(REWARD_TABLES):
        model.__table__.drop(bind=bind, checkfirst=True)
    if bind.dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS maestro_reward_ledger_immutable()")
