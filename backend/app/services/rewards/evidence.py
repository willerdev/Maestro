"""Turn existing Maestro records into proof that something happened.

Everything here only reads. A wallet row marked "posted" is not proof on its own: posted deposits include
admin credits, yields and expense transfers, and posted withdrawals include payouts that were never sent.

Investor, Flash Yield, Contracts, the investment project and Project Coin are never read here. Their returns
are calculated by the app, so using them earns nothing.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import (
    Account,
    AccountConnection,
    AccountGrant,
    AssetTransfer,
    BrokerCommand,
    ClosedTrade,
    CopyLink,
    CryptoPayment,
    MfaFactor,
    Organization,
    Strategy,
    StrategyAccount,
    User,
)
from app.models.entities import Session as AuthSession
from app.models.reward_entities import RewardLessonCompletion, RewardPayoutProof
from app.services.rewards.common import METRICS, aware

logger = logging.getLogger(__name__)

_HASH = re.compile(r"^[a-f0-9]{64}$")
# NOWPayments payout ids. Internal movements store words such as "bonus" in the same column.
_PAYOUT_ID = re.compile(r"^(\d{4,}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$", re.IGNORECASE)
_BROKER_METHODS = {"metaapi", "local_mt5"}
_PAID = {"paid", "finished"}
WINDOW_DAYS = 30

_FOUND_SECONDS = 24 * 3600
_RETRY_SECONDS = 1800
_chain_cache: dict[str, tuple[float, dict]] = {}


@dataclass(frozen=True)
class Evidence:
    at: datetime
    ref: str
    kind: str
    # Set when the same outside event must never pay two logins.
    key: str = ""


def collect(db: Session, user: User) -> dict[str, list[Evidence]]:
    """Every metric for one login, oldest first."""
    security = _security(db, user)
    lessons = _lessons(db, user)
    deposits = verified_deposits(db, user)
    bots = _bot_days(db, user)
    facts = {
        "security_verified": security,
        "first_deposit": deposits[:1],
        "first_withdrawal": verified_withdrawals(db, user)[:1],
        "bot_active_days": bots,
        "services_used": _services(db, user, deposits, bots),
        "lessons_completed": lessons,
        "active_days": _active_days(db, user),
        "onboarding_complete": [],
    }
    if security and lessons:
        facts["onboarding_complete"] = [max(security[0], lessons[0], key=lambda item: item.at)]
    assert set(facts) == set(METRICS)
    return {name: sorted(rows, key=lambda item: item.at) for name, rows in facts.items()}


def _security(db: Session, user: User) -> list[Evidence]:
    org = db.get(Organization, user.organization_id)
    if org is None or org.setup_completed_at is None:
        return []
    factor = db.scalar(select(MfaFactor).where(MfaFactor.user_id == user.id, MfaFactor.factor_type == "totp"))
    if factor is None or not factor.enabled or not factor.secret_ciphertext:
        return []
    return [Evidence(max(aware(factor.created_at), aware(org.setup_completed_at)), str(factor.id), "mfa_factor")]


def _lessons(db: Session, user: User) -> list[Evidence]:
    rows = db.scalars(select(RewardLessonCompletion).where(RewardLessonCompletion.user_id == user.id)).all()
    return [Evidence(aware(row.completed_at), str(row.id), "lesson") for row in rows]


def _active_days(db: Session, user: User) -> list[Evidence]:
    first: dict = {}
    for stamp in db.scalars(select(AuthSession.created_at).where(AuthSession.user_id == user.id).order_by(AuthSession.created_at)):
        moment = aware(stamp)
        first.setdefault(moment.date(), moment)
    return [Evidence(moment, day.isoformat(), "session") for day, moment in first.items()]


def verified_deposits(db: Session, user: User) -> list[Evidence]:
    found: list[Evidence] = []
    paid = db.execute(
        select(AssetTransfer, CryptoPayment)
        .join(
            CryptoPayment,
            (CryptoPayment.order_id == AssetTransfer.order_id) & (CryptoPayment.organization_id == AssetTransfer.organization_id),
        )
        .where(
            AssetTransfer.user_id == user.id,
            AssetTransfer.direction == "deposit",
            AssetTransfer.status == "posted",
            AssetTransfer.order_id != "",
            CryptoPayment.purpose == "deposit",
            CryptoPayment.status.in_(_PAID),
        )
    ).all()
    for transfer, payment in paid:
        found.append(Evidence(aware(payment.updated_at), str(transfer.id), "asset_transfer", f"pay:{payment.id}"))
    seen = {item.ref for item in found}
    for transfer in _hash_deposits(db, user):
        if str(transfer.id) in seen or _claimed_by_others(db, transfer):
            continue
        if _chain_confirms_deposit(db, transfer):
            found.append(Evidence(aware(transfer.created_at), str(transfer.id), "asset_transfer", f"tx:{transfer.provider_id}"))
    return sorted(found, key=lambda item: item.at)


def _hash_deposits(db: Session, user: User) -> list[AssetTransfer]:
    rows = db.scalars(
        select(AssetTransfer).where(
            AssetTransfer.user_id == user.id,
            AssetTransfer.direction == "deposit",
            AssetTransfer.status == "posted",
            func.length(AssetTransfer.provider_id) == 64,
        )
    ).all()
    return [row for row in rows if _HASH.fullmatch(row.provider_id)]


def _claimed_by_others(db: Session, transfer: AssetTransfer) -> bool:
    """One on-chain payment entered on several logins proves nothing for any of them."""
    owners = db.scalar(
        select(func.count(func.distinct(AssetTransfer.user_id))).where(
            AssetTransfer.organization_id == transfer.organization_id,
            AssetTransfer.provider_id == transfer.provider_id,
        )
    )
    return int(owners or 0) > 1


def _chain_confirms_deposit(db: Session, transfer: AssetTransfer) -> bool:
    from app.services.payment_service import public_deposit_address

    info = cached_lookup(transfer.provider_id)
    expected = public_deposit_address(db, transfer.organization_id)
    return bool(
        info
        and expected
        and chain_success(info)
        and str(info.get("to_address") or "") == expected
        and str(info.get("from_address") or "") not in {"", expected}
    )


def chain_success(info: dict) -> bool:
    """The lookup helper calls a transfer confirmed on weaker grounds, so check the raw result too."""
    return bool(
        info.get("confirmed")
        and str(info.get("contract_ret") or "").upper() == "SUCCESS"
        and info.get("block")
        and str(info.get("token") or "").upper().startswith("USDT")
    )


def verified_withdrawals(db: Session, user: User) -> list[Evidence]:
    rows = db.execute(
        select(AssetTransfer, RewardPayoutProof)
        .outerjoin(RewardPayoutProof, RewardPayoutProof.transfer_id == AssetTransfer.id)
        .where(AssetTransfer.user_id == user.id, AssetTransfer.direction == "withdraw", AssetTransfer.status == "posted")
    ).all()
    found = []
    for transfer, proof in rows:
        if proof is not None:
            found.append(Evidence(aware(transfer.created_at), str(transfer.id), "asset_transfer", f"tx:{proof.tx_hash}"))
        elif _PAYOUT_ID.fullmatch(transfer.provider_id or ""):
            found.append(Evidence(aware(transfer.created_at), str(transfer.id), "asset_transfer", f"payout:{transfer.provider_id}"))
    return sorted(found, key=lambda item: item.at)


def unproven_withdrawals(db: Session, organization_id) -> list[AssetTransfer]:
    """Withdrawals shown to customers as completed with nothing to show that money was sent."""
    rows = db.scalars(
        select(AssetTransfer)
        .outerjoin(RewardPayoutProof, RewardPayoutProof.transfer_id == AssetTransfer.id)
        .where(
            AssetTransfer.organization_id == organization_id,
            AssetTransfer.direction == "withdraw",
            AssetTransfer.status == "posted",
            # Moving wallet money into Investor stays inside Maestro, so there is no payout to prove.
            AssetTransfer.provider_id != "investor_fund",
            RewardPayoutProof.id.is_(None),
        )
        .order_by(AssetTransfer.created_at.desc())
    ).all()
    return [row for row in rows if not _PAYOUT_ID.fullmatch(row.provider_id or "")]


def _broker_accounts(db: Session, user: User) -> list[Account]:
    return list(
        db.scalars(
            select(Account)
            .join(AccountGrant, AccountGrant.account_id == Account.id)
            .where(AccountGrant.user_id == user.id, Account.connection_method.in_(_BROKER_METHODS))
        ).all()
    )


def _bot_days(db: Session, user: User) -> list[Evidence]:
    ids = [row.id for row in _broker_accounts(db, user)]
    if not ids:
        return []
    first: dict = {}

    def add(moment: datetime | None, ref: str) -> None:
        if moment is None:
            return
        moment = aware(moment)
        if moment.date() not in first or moment < first[moment.date()].at:
            first[moment.date()] = Evidence(moment, ref, "trade")

    trades = db.execute(
        select(ClosedTrade)
        .join(StrategyAccount, StrategyAccount.account_id == ClosedTrade.account_id)
        .join(Strategy, Strategy.id == StrategyAccount.strategy_id)
        .where(
            ClosedTrade.account_id.in_(ids),
            Strategy.status == "active",
            Strategy.magic_number.is_not(None),
            ClosedTrade.magic_number == Strategy.magic_number,
        )
    ).scalars()
    for trade in trades:
        add(trade.open_time or trade.close_time, f"trade:{trade.id}")

    followers = set(db.scalars(select(CopyLink.follower_account_id).where(CopyLink.follower_account_id.in_(ids), CopyLink.enabled.is_(True))))
    for account_id in followers:
        opened = {
            aware(moment).date()
            for moment in db.scalars(select(ClosedTrade.open_time).where(ClosedTrade.account_id == account_id, ClosedTrade.open_time.is_not(None)))
        }
        commands = db.scalars(
            select(BrokerCommand).where(
                BrokerCommand.account_id == account_id, BrokerCommand.command == "COPY_OPEN", BrokerCommand.acked_at.is_not(None)
            )
        )
        # The command alone only shows an instruction was sent; the trade shows the broker acted on it.
        for command in commands:
            if aware(command.acked_at).date() in opened:
                add(command.acked_at, f"copy:{command.id}")
    return sorted(first.values(), key=lambda item: item.at)


def _services(db: Session, user: User, deposits: list[Evidence], bots: list[Evidence]) -> list[Evidence]:
    found = []
    if deposits:
        found.append(Evidence(deposits[0].at, "wallet", "service"))
    connected = db.scalars(
        select(Account)
        .join(AccountGrant, AccountGrant.account_id == Account.id)
        .join(AccountConnection, AccountConnection.account_id == Account.id)
        .where(
            AccountGrant.user_id == user.id,
            Account.connection_method.in_(_BROKER_METHODS),
            AccountConnection.last_success_at.is_not(None),
        )
        .order_by(Account.created_at)
    ).first()
    if connected is not None:
        found.append(Evidence(aware(connected.created_at), "trading_account", "service"))
    if bots:
        found.append(Evidence(bots[0].at, "trading_bot", "service"))
    return sorted(found, key=lambda item: item.at)


def tenure(created_at: datetime, active: list[Evidence], now: datetime) -> tuple[int, Callable[[int], datetime | None]]:
    """Qualifying days, and when a given day count was reached.

    Membership is cut into 30-day windows from sign-up. A window counts if the person signed in during it.
    A quiet window pauses the count and never resets it. Balances are not considered.
    """
    start = aware(created_at)
    windows = {(item.at - start).days // WINDOW_DAYS for item in active if item.at >= start}
    spans: list[tuple[datetime, float]] = []
    for index in sorted(windows):
        opened = start + timedelta(days=index * WINDOW_DAYS)
        length = min(WINDOW_DAYS, (now - opened).total_seconds() / 86400)
        if length > 0:
            spans.append((opened, length))

    def reached(days: int) -> datetime | None:
        total = 0.0
        for opened, length in spans:
            if total + length >= days:
                return opened + timedelta(days=days - total)
            total += length
        return None

    return int(sum(length for _, length in spans)), reached


def cached_lookup(tx_hash: str) -> dict | None:
    entry = _chain_cache.get(tx_hash)
    return entry[1] if entry and entry[1] else None


def refresh_chain_cache(db: Session, organization_id, *, lookup: Callable[[str], dict] | None = None) -> None:
    """Fetch deposit hashes from Tronscan before any row is locked, so awarding never waits on the network."""
    from app.services.tronscan_service import TronscanError, lookup_transaction

    fetch = lookup or lookup_transaction
    hashes = db.scalars(
        select(AssetTransfer.provider_id)
        .where(
            AssetTransfer.organization_id == organization_id,
            AssetTransfer.direction == "deposit",
            AssetTransfer.status == "posted",
            func.length(AssetTransfer.provider_id) == 64,
        )
        .distinct()
    ).all()
    now = time.monotonic()
    for tx_hash in hashes:
        if not _HASH.fullmatch(tx_hash):
            continue
        entry = _chain_cache.get(tx_hash)
        if entry and entry[0] > now:
            continue
        try:
            info = fetch(tx_hash)
        except TronscanError:
            info = {}
        except Exception:
            logger.exception("reward_chain_lookup_failed")
            info = {}
        _chain_cache[tx_hash] = (now + (_FOUND_SECONDS if info else _RETRY_SECONDS), info)
