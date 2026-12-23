from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.reward_entities import (
    LoyaltyMilestone,
    RewardCatalogItem,
    RewardLesson,
    RewardMission,
    RewardRule,
    RewardSettings,
    RewardTier,
)

RULES = [
    ("account_verification", "Account security verification", "Finish setup and turn on the authenticator app.", "security_verified", 1, 100),
    ("first_deposit", "First verified deposit", "Paid once, after the payment provider or the blockchain confirms it.", "first_deposit", 1, 150),
    ("first_withdrawal", "First verified withdrawal", "Paid once, after the payout is proven to have been sent.", "first_withdrawal", 1, 50),
    ("bot_seven_days", "Trading bot, 7 active days", "Seven separate days with real broker activity from an enabled bot.", "bot_active_days", 7, 100),
    ("second_service", "Second eligible service", "Start using a second eligible Maestro service.", "services_used", 2, 200),
    ("education_module", "Educational module", "Finish a lesson and pass its questions.", "lessons_completed", 1, 100),
]

# code, name, days, lifetime points, activities, benefits
TIERS = [
    ("BRONZE", "Bronze", 0, 0, 0, ["Basic rewards", "Standard support", "Basic missions"]),
    ("SILVER", "Silver", 30, 300, 2, ["Additional missions", "Additional rewards", "Eligible service discounts"]),
    ("GOLD", "Gold", 90, 1000, 4, ["Premium missions", "Priority customer support", "Eligible fee discounts"]),
    ("PLATINUM", "Platinum", 180, 2000, 6, ["Dedicated account assistance", "Premium platform benefits", "Exclusive campaigns"]),
    ("DIAMOND", "Diamond", 365, 5000, 8, ["Highest loyalty benefits", "VIP support", "Exclusive campaigns and events"]),
]

MILESTONES = [
    (30, "First Milestone", 200),
    (90, "Established Member", 500),
    (180, "Loyal Member", 1200),
    (365, "Maestro Veteran", 3000),
    (730, "Maestro Legend", 5000),
]

MISSIONS = [
    ("Run your bot on five days", "Use an eligible trading bot on five separate days this month.", "bot_active_days", 5, "monthly", 50),
    ("Secure your account", "Turn on the authenticator app.", "security_verified", 1, "once", 25),
    ("Learn something this week", "Complete a trading education lesson.", "lessons_completed", 1, "weekly", 25),
    ("Explore a second service", "Try a second eligible Maestro service.", "services_used", 2, "once", 50),
    ("Stay in touch", "Sign in on four separate days this month. No balance is needed.", "active_days", 4, "monthly", 25),
    ("Complete onboarding", "Secure your account and finish your first lesson.", "onboarding_complete", 1, "once", 50),
]

# Everything starts unavailable: an administrator confirms the benefit can really be delivered first.
CATALOG = [
    ("bot-discount", "Trading bot subscription discount", "A discount on your next eligible bot subscription.", "chart", 800),
    ("premium-bot", "Premium bot access", "Time-limited access to a premium trading bot.", "chart", 1500),
    ("service-discount", "Service discount", "A discount on an eligible platform service.", "card", 600),
    ("fee-voucher", "Fee discount voucher", "Money off an eligible platform fee.", "card", 500),
    ("premium-education", "Premium educational content", "Unlock an in-depth course.", "book", 300),
    ("vip-month", "VIP membership benefits", "One month of VIP benefits.", "shield", 2500),
    ("gift", "Exclusive promotional gift", "A limited promotional gift.", "coin", 1200),
]

LESSONS = [
    (
        "risk-basics",
        "Trading risk basics",
        "Every trade can lose money, and past results do not predict future ones.\n\n"
        "Risk only what you can afford to lose. Many traders limit each trade to around 1% of their account, so a run of losses does not end it.\n\n"
        "Leverage makes gains and losses larger by the same amount.\n\n"
        "No genuine strategy can promise a fixed daily return. Treat any promise of steady, guaranteed profit as a warning sign, whoever makes it.",
        [
            {"question": "What does leverage do?", "options": ["Only increases gains", "Increases both gains and losses", "Removes risk"], "answer": 1},
            {"question": "Someone promises a guaranteed daily profit. What is that?", "options": ["A warning sign", "Normal for good strategies", "Proof of skill"], "answer": 0},
            {"question": "How much should you put at risk?", "options": ["All of your savings", "Borrowed money", "Only what you can afford to lose"], "answer": 2},
        ],
    ),
    (
        "account-security",
        "Keeping your account safe",
        "Use a password you do not use anywhere else, and turn on the authenticator app.\n\n"
        "Never share a one-time code. Support staff do not need it.\n\n"
        "Check the full wallet address before you send crypto. A confirmed blockchain transfer cannot be reversed.\n\n"
        "Keep your own record of deposits and withdrawals, including the transaction hash, so you can check every payment yourself.",
        [
            {"question": "Who should you give a one-time code to?", "options": ["Support staff", "Nobody", "A friend"], "answer": 1},
            {"question": "Can a confirmed blockchain transfer be reversed?", "options": ["Yes, within a day", "Yes, for a fee", "No"], "answer": 2},
            {"question": "What lets you check a crypto payment yourself?", "options": ["The transaction hash", "A screenshot", "The amount alone"], "answer": 0},
        ],
    ),
]


def ensure_settings(db: Session, organization_id) -> RewardSettings:
    """Create the switched-off settings row and the starting configuration once per organization."""
    query = select(RewardSettings).where(RewardSettings.organization_id == organization_id)
    row = db.scalar(query)
    if row is not None:
        return row
    created = db.scalar(
        insert(RewardSettings)
        .values(organization_id=organization_id)
        .on_conflict_do_nothing(index_elements=["organization_id"])
        .returning(RewardSettings.id)
    )
    if created is not None:
        _seed(db, organization_id)
    return db.scalar(query)


def _seed(db: Session, org) -> None:
    for code, name, description, metric, threshold, points in RULES:
        db.add(RewardRule(organization_id=org, code=code, name=name, description=description, metric=metric, threshold=threshold, points=points))
    for rank, (code, name, days, lifetime, activities, benefits) in enumerate(TIERS):
        db.add(
            RewardTier(
                organization_id=org,
                code=code,
                name=name,
                rank=rank,
                min_tenure_days=days,
                min_lifetime_points=lifetime,
                min_activities=activities,
                benefits=benefits,
            )
        )
    for days, name, points in MILESTONES:
        db.add(LoyaltyMilestone(organization_id=org, days=days, name=name, points=points))
    for name, description, metric, target, period, points in MISSIONS:
        db.add(
            RewardMission(
                organization_id=org, name=name, description=description, metric=metric, target=target, period=period, points=points, status="active"
            )
        )
    for code, name, description, icon, points in CATALOG:
        db.add(
            RewardCatalogItem(
                organization_id=org,
                code=code,
                name=name,
                description=description,
                icon=icon,
                points=points,
                conditions="Issued by the Maestro team after review. No cash value and cannot be withdrawn.",
            )
        )
    for code, title, body, questions in LESSONS:
        db.add(RewardLesson(organization_id=org, code=code, title=title, body=body, questions=questions))
    db.flush()
