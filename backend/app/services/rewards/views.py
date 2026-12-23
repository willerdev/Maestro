"""What a signed-in member sees. Nothing here awards points."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import User
from app.models.reward_entities import (
    LoyaltyMilestone,
    MissionProgress,
    RewardCatalogItem,
    RewardLesson,
    RewardLessonCompletion,
    RewardMission,
    RewardRedemption,
    RewardSettings,
    RewardTransaction,
)
from app.services.rewards.common import METRICS, RewardError, account_for, iso, tier_rank, tiers_for, utcnow
from app.services.rewards.engine import mission_states, process_user, standing
from app.services.rewards.evidence import collect, tenure
from app.services.rewards.store import blocked_reason, reserve

PASS_SHARE = 0.8


def overview(db: Session, user: User, settings: RewardSettings) -> dict:
    account = account_for(db, user)
    body = membership(db, user)
    missions_body = missions(db, user, settings)
    return {
        "name": user.full_name or user.email.split("@")[0],
        "suspended": account.suspended,
        "balance": int(account.balance),
        "lifetime_earned": int(account.lifetime_earned),
        "lifetime_redeemed": int(account.lifetime_redeemed),
        "membership": body,
        "active_missions": sum(1 for row in missions_body["active"] if not row["completed"]),
        "completed_missions": len(missions_body["history"]),
        "recent": history(db, user, limit=5)["items"],
    }


def membership(db: Session, user: User) -> dict:
    tiers = tiers_for(db, user.organization_id)
    account = account_for(db, user)
    now = utcnow()
    held = standing(db, user, collect(db, user), now)
    rank = tier_rank(tiers, account.tier_code)
    current = next((tier for tier in tiers if tier.code == account.tier_code), None)
    upcoming = next((tier for tier in tiers if tier.rank > rank), None)
    requirements = []
    if upcoming is not None:
        requirements = [
            _need("Active membership days", held["tenure_days"], upcoming.min_tenure_days),
            _need("Lifetime points", held["lifetime_points"], upcoming.min_lifetime_points),
            _need("Completed activities", held["activities"], upcoming.min_activities),
        ]
    return {
        "tier": {"code": account.tier_code, "name": current.name if current else account.tier_code.title()},
        "next_tier": {"code": upcoming.code, "name": upcoming.name} if upcoming else None,
        # The slowest requirement decides, so the bar never looks nearly done while something is missing.
        "progress": min((row["share"] for row in requirements), default=100),
        "requirements": requirements,
        "tiers": [
            {
                "code": tier.code,
                "name": tier.name,
                "benefits": tier.benefits,
                "min_tenure_days": tier.min_tenure_days,
                "min_lifetime_points": int(tier.min_lifetime_points),
                "min_activities": tier.min_activities,
                "current": tier.code == account.tier_code,
                "unlocked": tier.rank <= rank,
            }
            for tier in tiers
        ],
    }


def _need(label: str, have: int, need: int) -> dict:
    share = 100 if need <= 0 else max(0, min(100, int(have * 100 / need)))
    return {"label": label, "have": int(have), "need": int(need), "share": share}


def missions(db: Session, user: User, settings: RewardSettings) -> dict:
    now = utcnow()
    saved = {
        (row.mission_id, row.period_key): row
        for row in db.scalars(select(MissionProgress).where(MissionProgress.user_id == user.id))
    }
    active = []
    for state in mission_states(db, user, settings, collect(db, user), now):
        row = saved.get((state.mission.id, state.period_key))
        done = bool(row and row.completed_at)
        active.append(
            {
                "id": str(state.mission.id),
                "name": state.mission.name,
                "description": state.mission.description,
                "metric": METRICS.get(state.mission.metric, state.mission.metric),
                "period": state.mission.period,
                "progress": state.progress,
                "target": state.mission.target,
                "points": int(state.mission.points),
                "ends_at": iso(state.mission.ends_at) or _period_end(state.mission.period, now),
                "completed": done,
                "paid": bool(row and row.transaction_id),
            }
        )
    names = dict(db.execute(select(RewardMission.id, RewardMission.name).where(RewardMission.organization_id == user.organization_id)).all())
    done_rows = sorted((row for row in saved.values() if row.transaction_id), key=lambda row: row.completed_at, reverse=True)
    paid = dict(
        db.execute(select(RewardTransaction.id, RewardTransaction.points).where(RewardTransaction.id.in_([row.transaction_id for row in done_rows]))).all()
    )
    return {
        "active": sorted(active, key=lambda row: (row["completed"], row["name"])),
        "history": [
            {
                "name": names.get(row.mission_id, "Mission"),
                "period": row.period_key,
                "points": int(paid.get(row.transaction_id, 0)),
                "completed_at": iso(row.completed_at),
            }
            for row in done_rows[:50]
        ],
    }


def _period_end(period: str, now) -> str:
    from app.services.rewards.engine import period_window

    return iso(period_window(period, now)[2])


def catalog(db: Session, user: User, settings: RewardSettings) -> dict:
    now = utcnow()
    account = account_for(db, user)
    tiers = tiers_for(db, user.organization_id)
    money = reserve(db, settings)
    items = db.scalars(
        select(RewardCatalogItem)
        .where(RewardCatalogItem.organization_id == user.organization_id, RewardCatalogItem.active.is_(True))
        .order_by(RewardCatalogItem.points)
    ).all()
    cards = []
    for item in items:
        reason = blocked_reason(db, item, user, account, tiers, money, now)
        cards.append(
            {
                "id": str(item.id),
                "name": item.name,
                "description": item.description,
                "icon": item.icon,
                "conditions": item.conditions,
                "points": int(item.points),
                "stock": item.stock,
                "per_user_limit": item.per_user_limit,
                "min_tier": item.min_tier,
                "voucher_days": item.voucher_days,
                "expires_at": iso(item.expires_at),
                "can_redeem": not reason,
                "reason": reason,
            }
        )
    return {"balance": int(account.balance), "items": cards, "redemptions": redemptions(db, user)}


def redemptions(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(RewardRedemption).where(RewardRedemption.user_id == user.id).order_by(RewardRedemption.created_at.desc()).limit(50)).all()
    return [redemption_card(row) for row in rows]


def redemption_card(row: RewardRedemption) -> dict:
    return {
        "id": str(row.id),
        "name": row.item_name,
        "points": int(row.points),
        "voucher_code": row.voucher_code,
        "status": row.status,
        "note": row.note,
        "expires_at": iso(row.expires_at),
        "created_at": iso(row.created_at),
    }


def journey(db: Session, user: User) -> dict:
    days, reached = tenure(user.created_at, collect(db, user)["active_days"], utcnow())
    paid = set(
        db.scalars(select(RewardTransaction.source_key).where(RewardTransaction.user_id == user.id, RewardTransaction.source_key.like("milestone:%")))
    )
    rows = db.scalars(
        select(LoyaltyMilestone)
        .where(LoyaltyMilestone.organization_id == user.organization_id, LoyaltyMilestone.active.is_(True))
        .order_by(LoyaltyMilestone.days)
    ).all()
    return {
        "qualifying_days": days,
        "member_since": iso(user.created_at),
        "rule": "A 30-day period counts when you sign in at least once during it. Quiet periods pause your progress and never reset it. No balance is needed.",
        "milestones": [
            {
                "days": row.days,
                "name": row.name,
                "points": int(row.points),
                "benefit": row.benefit,
                "reached": reached(row.days) is not None,
                "reached_at": iso(reached(row.days)),
                "paid": f"milestone:{row.days}:{user.id}" in paid,
                "progress": max(0, min(100, int(days * 100 / row.days))),
            }
            for row in rows
        ],
    }


def history(db: Session, user: User, *, limit: int = 50, offset: int = 0) -> dict:
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))
    rows = db.scalars(
        select(RewardTransaction)
        .where(RewardTransaction.user_id == user.id)
        .order_by(RewardTransaction.created_at.desc(), RewardTransaction.id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "kind": row.kind,
                "points": int(row.points),
                "balance_after": int(row.balance_after),
                "description": row.description,
                "created_at": iso(row.created_at),
            }
            for row in rows[:limit]
        ],
        "more": len(rows) > limit,
    }


def lessons(db: Session, user: User) -> list[dict]:
    done = {row.lesson_id: row for row in db.scalars(select(RewardLessonCompletion).where(RewardLessonCompletion.user_id == user.id))}
    rows = db.scalars(select(RewardLesson).where(RewardLesson.organization_id == user.organization_id, RewardLesson.active.is_(True)).order_by(RewardLesson.title))
    return [
        {
            "code": row.code,
            "title": row.title,
            "body": row.body,
            "questions": [{"question": item["question"], "options": item["options"]} for item in row.questions],
            "completed_at": iso(done[row.id].completed_at) if row.id in done else "",
        }
        for row in rows
    ]


def answer_lesson(db: Session, user: User, settings: RewardSettings, code: str, answers: list[int]) -> dict:
    lesson = db.scalar(
        select(RewardLesson).where(RewardLesson.organization_id == user.organization_id, RewardLesson.code == code, RewardLesson.active.is_(True))
    )
    if lesson is None:
        raise RewardError(404, "That lesson was not found")
    if len(answers) != len(lesson.questions):
        raise RewardError(400, "Answer every question")
    right = sum(1 for given, item in zip(answers, lesson.questions) if given == item["answer"])
    passed = right >= PASS_SHARE * len(lesson.questions)
    if passed:
        from sqlalchemy.dialects.postgresql import insert

        db.execute(
            insert(RewardLessonCompletion)
            .values(organization_id=user.organization_id, lesson_id=lesson.id, user_id=user.id)
            .on_conflict_do_nothing(index_elements=["lesson_id", "user_id"])
        )
        db.flush()
        process_user(db, user, settings)
    return {"passed": passed, "correct": right, "total": len(lesson.questions)}
