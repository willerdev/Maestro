"""Maestro Rewards tables. Points are whole numbers and money is whole cents; neither touches wallet balances."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DDL,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.models.base import Base, utcnow


def _id():
    return mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _org():
    return mapped_column(ForeignKey("organizations.id"), index=True)


def _user():
    return mapped_column(ForeignKey("users.id"), index=True)


def _now():
    return mapped_column(DateTime(timezone=True), default=utcnow)


def _touched():
    return mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RewardSettings(Base):
    __tablename__ = "reward_settings"
    __table_args__ = (UniqueConstraint("organization_id"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Activity before this moment earns nothing unless include_history is approved.
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    include_history: Mapped[bool] = mapped_column(Boolean, default=False)
    monthly_budget_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    # Estimated cost of one point in millionths of a dollar, used only for the liability report.
    point_cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    backup_ref: Mapped[str] = mapped_column(String(200), default="")
    shared_secret_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = _touched()


class RewardTier(Base):
    __tablename__ = "reward_tiers"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(80))
    rank: Mapped[int] = mapped_column(Integer)
    min_tenure_days: Mapped[int] = mapped_column(Integer, default=0)
    min_lifetime_points: Mapped[int] = mapped_column(BigInteger, default=0)
    min_activities: Mapped[int] = mapped_column(Integer, default=0)
    benefits: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = _touched()


class RewardAccount(Base):
    __tablename__ = "reward_accounts"
    __table_args__ = (UniqueConstraint("user_id"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # Can go below zero only when a reversal takes back points that were already spent.
    balance: Mapped[int] = mapped_column(BigInteger, default=0)
    lifetime_earned: Mapped[int] = mapped_column(BigInteger, default=0)
    lifetime_redeemed: Mapped[int] = mapped_column(BigInteger, default=0)
    tier_code: Mapped[str] = mapped_column(String(32), default="BRONZE")
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    suspended_reason: Mapped[str] = mapped_column(String(240), default="")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _touched()


class RewardCampaign(Base):
    __tablename__ = "reward_campaigns"

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(16), default="paused")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    budget_points: Mapped[int] = mapped_column(BigInteger, default=0)
    budget_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _touched()


class RewardTransaction(Base):
    """Append-only points ledger. Corrections are new reversal rows."""

    __tablename__ = "reward_transactions"
    __table_args__ = (
        UniqueConstraint("organization_id", "source_key"),
        CheckConstraint("points <> 0", name="ck_reward_transactions_points"),
        Index("ix_reward_transactions_user_time", "user_id", "created_at"),
        # One outside event, such as an on-chain hash, can only ever pay one login.
        Index(
            "uq_reward_transactions_evidence",
            "organization_id",
            "evidence_key",
            unique=True,
            postgresql_where=text("evidence_key <> ''"),
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reward_accounts.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    points: Mapped[int] = mapped_column(BigInteger)
    balance_after: Mapped[int] = mapped_column(BigInteger)
    source_key: Mapped[str] = mapped_column(String(160))
    evidence_key: Mapped[str] = mapped_column(String(160), default="")
    source_type: Mapped[str] = mapped_column(String(40), default="")
    source_ref: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(String(240), default="")
    reason: Mapped[str] = mapped_column(String(500), default="")
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reward_campaigns.id"), nullable=True, index=True)
    reverses_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reward_transactions.id"), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    occurred_at: Mapped[datetime] = _now()
    created_at: Mapped[datetime] = _now()


class RewardRule(Base):
    __tablename__ = "reward_rules"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    code: Mapped[str] = mapped_column(String(48))
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(500), default="")
    metric: Mapped[str] = mapped_column(String(40))
    threshold: Mapped[int] = mapped_column(Integer, default=1)
    points: Mapped[int] = mapped_column(BigInteger, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = _touched()


class RewardTierHistory(Base):
    __tablename__ = "reward_tier_history"

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = _user()
    from_code: Mapped[str] = mapped_column(String(32), default="")
    to_code: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(String(240), default="")
    created_at: Mapped[datetime] = _now()


class LoyaltyMilestone(Base):
    __tablename__ = "loyalty_milestones"
    __table_args__ = (UniqueConstraint("organization_id", "days"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    days: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    points: Mapped[int] = mapped_column(BigInteger, default=0)
    benefit: Mapped[str] = mapped_column(String(240), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = _touched()


class RewardMission(Base):
    __tablename__ = "reward_missions"

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(500), default="")
    metric: Mapped[str] = mapped_column(String(40))
    target: Mapped[int] = mapped_column(Integer, default=1)
    period: Mapped[str] = mapped_column(String(16), default="once")
    points: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(16), default="paused", index=True)
    min_tier: Mapped[str] = mapped_column(String(32), default="BRONZE")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reward_campaigns.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _touched()


class MissionProgress(Base):
    __tablename__ = "mission_progress"
    __table_args__ = (UniqueConstraint("mission_id", "user_id", "period_key"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    mission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reward_missions.id"), index=True)
    user_id: Mapped[uuid.UUID] = _user()
    period_key: Mapped[str] = mapped_column(String(24))
    progress: Mapped[int] = mapped_column(Integer, default=0)
    target: Mapped[int] = mapped_column(Integer, default=1)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reward_transactions.id"), nullable=True)
    updated_at: Mapped[datetime] = _touched()


class RewardCatalogItem(Base):
    __tablename__ = "reward_catalog"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    code: Mapped[str] = mapped_column(String(48))
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(500), default="")
    icon: Mapped[str] = mapped_column(String(300), default="")
    conditions: Mapped[str] = mapped_column(String(500), default="")
    points: Mapped[int] = mapped_column(BigInteger)
    cost_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    stock: Mapped[int | None] = mapped_column(Integer, nullable=True)
    per_user_limit: Mapped[int] = mapped_column(Integer, default=1)
    min_tier: Mapped[str] = mapped_column(String(32), default="BRONZE")
    voucher_days: Mapped[int] = mapped_column(Integer, default=90)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reward_campaigns.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _touched()


class RewardRedemption(Base):
    __tablename__ = "reward_redemptions"
    __table_args__ = (UniqueConstraint("user_id", "request_key"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = _user()
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reward_catalog.id"), index=True)
    item_name: Mapped[str] = mapped_column(String(160))
    request_key: Mapped[str] = mapped_column(String(80))
    points: Mapped[int] = mapped_column(BigInteger)
    cost_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    voucher_code: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    note: Mapped[str] = mapped_column(String(500), default="")
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reward_campaigns.id"), nullable=True, index=True)
    # Set on fulfilment, so a slow fulfilment never eats into the customer's time.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _touched()


class RewardAllocation(Base):
    """Money set aside for reward costs, with where it came from."""

    __tablename__ = "reward_allocations"

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    source_kind: Mapped[str] = mapped_column(String(32))
    source_ref: Mapped[str] = mapped_column(String(200))
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = _now()


class RewardPayoutProof(Base):
    """On-chain proof that a withdrawal was paid. Kept apart so the wallet row is never edited."""

    __tablename__ = "reward_payout_proofs"
    __table_args__ = (UniqueConstraint("transfer_id"), UniqueConstraint("tx_hash"))

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    transfer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("asset_transfers.id"))
    tx_hash: Mapped[str] = mapped_column(String(64))
    to_address: Mapped[str] = mapped_column(String(180))
    amount: Mapped[str] = mapped_column(String(40))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = _now()


class RewardLesson(Base):
    __tablename__ = "reward_lessons"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    code: Mapped[str] = mapped_column(String(48))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    # [{"question": str, "options": [str], "answer": int}]; the answer never leaves the server.
    questions: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = _touched()


class RewardLessonCompletion(Base):
    __tablename__ = "reward_lesson_completions"
    __table_args__ = (UniqueConstraint("lesson_id", "user_id"),)

    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    lesson_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reward_lessons.id"), index=True)
    user_id: Mapped[uuid.UUID] = _user()
    completed_at: Mapped[datetime] = _now()


REWARD_TABLES = [
    RewardSettings,
    RewardTier,
    RewardAccount,
    RewardCampaign,
    RewardTransaction,
    RewardRule,
    RewardTierHistory,
    LoyaltyMilestone,
    RewardMission,
    MissionProgress,
    RewardCatalogItem,
    RewardRedemption,
    RewardAllocation,
    RewardPayoutProof,
    RewardLesson,
    RewardLessonCompletion,
]

LEDGER_GUARD_SQL = (
    """
    CREATE OR REPLACE FUNCTION maestro_reward_ledger_immutable()
    RETURNS trigger AS $$
    BEGIN
      RAISE EXCEPTION 'reward_transactions are immutable';
    END;
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS reward_transactions_no_update ON reward_transactions",
    """
    CREATE TRIGGER reward_transactions_no_update
    BEFORE UPDATE OR DELETE ON reward_transactions
    FOR EACH ROW EXECUTE FUNCTION maestro_reward_ledger_immutable()
    """,
)

for _statement in LEDGER_GUARD_SQL:
    event.listen(RewardTransaction.__table__, "after_create", DDL(_statement).execute_if(dialect="postgresql"))


@event.listens_for(RewardTransaction, "before_update", propagate=True)
@event.listens_for(RewardTransaction, "before_delete", propagate=True)
def _block_ledger_change(mapper, connection, target) -> None:
    raise ValueError("reward_transactions are immutable")
