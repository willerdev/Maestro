"""Conditions that must hold before Rewards can be switched on for customers. There is no override."""

from __future__ import annotations

import inspect

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.chain_entities import ContractStake
from app.models.entities import FlashYieldPosition, InvestorDesk, User
from app.models.reward_entities import RewardSettings
from app.services.rewards.evidence import unproven_withdrawals
from app.services.rewards.store import reserve

REWARDS_MIGRATION = 40


def launch_gates(db: Session, settings: RewardSettings) -> list[dict]:
    org = settings.organization_id
    held = _computed_return_holdings(db, org)
    unproven = len(unproven_withdrawals(db, org))
    unsigned = accepts_unsigned_tokens()
    revision = _revision(db)
    money = reserve(db, settings)
    return [
        _gate(
            "returns",
            "No customer money is in products with calculated returns",
            held == 0,
            f"{held} active Investor, Flash Yield or Contract holdings have returns calculated by the app, not earned from trading.",
        ),
        _gate(
            "payouts",
            "Every completed withdrawal is proven paid",
            unproven == 0,
            f"{unproven} withdrawals are marked completed with no payout ID or transaction hash.",
        ),
        _gate(
            "tokens",
            "Only signed login tokens are accepted",
            not unsigned and settings.shared_secret_confirmed,
            "The API still accepts tokens with an invalid signature." if unsigned else "Confirm that every API host uses the same signing secret.",
        ),
        _gate(
            "database",
            "Database is backed up and migrated",
            bool(settings.backup_ref) and _number(revision) >= REWARDS_MIGRATION,
            f"Record a backup reference. The database is at migration {revision or 'unknown'}.",
        ),
        _gate(
            "budget",
            "A funded rewards budget is recorded",
            money["available_cents"] > 0 and settings.monthly_budget_cents > 0,
            "Record an allocation with its source and set a monthly budget.",
        ),
    ]


def _gate(code: str, label: str, passed: bool, detail: str) -> dict:
    return {"code": code, "label": label, "passed": bool(passed), "detail": "" if passed else detail}


def _computed_return_holdings(db: Session, org) -> int:
    def count(model, *where) -> int:
        return int(db.scalar(select(func.count()).select_from(model).where(*where)) or 0)

    return (
        count(InvestorDesk, InvestorDesk.organization_id == org, InvestorDesk.funded_amount > 0)
        + count(FlashYieldPosition, FlashYieldPosition.organization_id == org, FlashYieldPosition.status.in_(("open", "stopping")))
        + count(ContractStake, ContractStake.organization_id == org, ContractStake.status == "hold")
        + count(User, User.organization_id == org, User.investment_project.is_(True), User.is_active.is_(True))
    )


def accepts_unsigned_tokens() -> bool:
    """Reads the live login check itself, so this clears only when the fallback is really gone."""
    from app.api import deps

    return '"verify_signature": False' in inspect.getsource(deps.get_principal)


def _revision(db: Session) -> str:
    if db.scalar(text("SELECT to_regclass('alembic_version')")) is None:
        return ""
    return str(db.scalar(text("SELECT version_num FROM alembic_version LIMIT 1")) or "")


def _number(revision: str) -> int:
    prefix = revision.split("_", 1)[0]
    return int(prefix) if prefix.isdigit() else 0
