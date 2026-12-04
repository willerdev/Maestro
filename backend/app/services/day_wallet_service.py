"""One temporary wallet for each day Project Coin was earned.

The day wallet stays open until that day's coin is converted or reserved for
a withdrawal. A withdrawal names the day it comes from.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.chain.money import UNIT, format_amount
from app.models.chain_entities import ChainTxRow, ChainWallet, MiningRewardLedger
from app.models.entities import AssetTransfer, CoinDayHold, User
from app.services.asset_service import AssetError, _available, request_withdrawal
from app.services.conversion_service import pcoin_hold, public_settings
from app.services.pending_service import ensure_pending_tables, queue_withdrawal


def _day_key(column):
    # date() stays on the indexed timestamp. Casting the whole value to text
    # makes Postgres read every chain row before the wallet can answer.
    return func.date(column)


def open_day_wallets(db: Session, user: User, convertible_atomic: int | None = None) -> list[dict]:
    ensure_pending_tables(db)
    earned: dict[date, int] = defaultdict(int)
    reward_day = _day_key(MiningRewardLedger.created_at)
    reward_rows = db.execute(
        select(reward_day, func.coalesce(func.sum(MiningRewardLedger.amount_atomic), 0))
        .where(
            MiningRewardLedger.organization_id == user.organization_id,
            MiningRewardLedger.user_id == user.id,
            MiningRewardLedger.amount_atomic > 0,
        )
        .group_by(reward_day)
    ).all()
    for earned_on, total in reward_rows:
        if earned_on is not None:
            earned[_as_date(earned_on)] += int(total or 0)
    wallet = db.scalar(select(ChainWallet).where(ChainWallet.organization_id == user.organization_id, ChainWallet.user_id == user.id))
    if wallet is not None:
        chain_day = _day_key(ChainTxRow.created_at)
        chain_rows = db.execute(
            select(chain_day, func.coalesce(func.sum(ChainTxRow.amount), 0))
            .where(
                ChainTxRow.organization_id == user.organization_id,
                ChainTxRow.recipient == wallet.address,
                ChainTxRow.kind == "reward",
                ChainTxRow.block_height.is_not(None),
                ChainTxRow.amount > 0,
            )
            .group_by(chain_day)
        ).all()
        for earned_on, total in chain_rows:
            if earned_on is not None:
                earned[_as_date(earned_on)] += int(total or 0)
    converted = pcoin_hold(db, user.organization_id, user.id)
    reserved = {
        _as_date(row.earned_on): int(row.total or 0)
        for row in db.execute(
            select(CoinDayHold.earned_on, func.coalesce(func.sum(CoinDayHold.pcoin_atomic), 0).label("total"))
            .where(
                CoinDayHold.organization_id == user.organization_id,
                CoinDayHold.user_id == user.id,
                CoinDayHold.status == "reserved",
            )
            .group_by(CoinDayHold.earned_on)
        ).all()
    }
    rate = Decimal(str(public_settings(db, user.organization_id)["rate"] or "1000"))
    if rate <= 0:
        rate = Decimal("1000")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    fresh = _fresh_by_day(db, user, wallet, cutoff)
    budget = None if convertible_atomic is None else max(0, int(convertible_atomic))
    open_rows = []
    for earned_on in sorted(earned):
        left = earned[earned_on]
        used = min(left, converted)
        left -= used
        converted -= used
        left -= reserved.get(earned_on, 0)
        if left <= 0:
            continue
        fresh_here = min(left, fresh.get(earned_on, 0))
        mature = left - fresh_here
        if budget is None:
            convertible = mature
        else:
            convertible = min(mature, budget)
            budget -= convertible
        visible = convertible + fresh_here
        if visible <= 0:
            continue
        usdt = (Decimal(visible) / Decimal(UNIT) / rate).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
        open_rows.append(
            {
                "date": earned_on.isoformat(),
                "pcoin": format_amount(visible),
                "usdt": format(usdt, "f"),
                "atomic": visible,
                "convertible": format_amount(convertible),
                "locked": format_amount(fresh_here),
                "can_convert": convertible > 0,
            }
        )
    return open_rows


def _fresh_by_day(db: Session, user: User, wallet: ChainWallet | None, cutoff: datetime) -> dict[date, int]:
    found: dict[date, int] = defaultdict(int)
    reward_day = _day_key(MiningRewardLedger.created_at)
    reward_rows = db.execute(
        select(reward_day, func.coalesce(func.sum(MiningRewardLedger.amount_atomic), 0))
        .where(
            MiningRewardLedger.organization_id == user.organization_id,
            MiningRewardLedger.user_id == user.id,
            MiningRewardLedger.amount_atomic > 0,
            MiningRewardLedger.created_at > cutoff,
        )
        .group_by(reward_day)
    ).all()
    for earned_on, total in reward_rows:
        if earned_on is not None:
            found[_as_date(earned_on)] += int(total or 0)
    if wallet is None:
        return found
    chain_day = _day_key(ChainTxRow.created_at)
    chain_rows = db.execute(
        select(chain_day, func.coalesce(func.sum(ChainTxRow.amount), 0))
        .where(
            ChainTxRow.organization_id == user.organization_id,
            ChainTxRow.recipient == wallet.address,
            ChainTxRow.kind == "reward",
            ChainTxRow.block_height.is_not(None),
            ChainTxRow.amount > 0,
            ChainTxRow.created_at > cutoff,
        )
        .group_by(chain_day)
    ).all()
    for earned_on, total in chain_rows:
        if earned_on is not None:
            found[_as_date(earned_on)] += int(total or 0)
    return found


def prepare_dated_withdrawal(db: Session, user: User, amount: Decimal, address: str, ip: str, earned_on: date | None) -> dict:
    cash = Decimal(amount).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    if cash <= 0:
        raise AssetError(400, "Enter an amount")
    hold = None
    if earned_on is not None:
        day = next((row for row in open_day_wallets(db, user) if row["date"] == earned_on.isoformat()), None)
        if day is None:
            raise AssetError(400, "Choose a day that still has unconverted coin")
        if cash > Decimal(day["usdt"]):
            raise AssetError(400, "That day does not have enough unconverted coin")
        rate = Decimal(str(public_settings(db, user.organization_id)["rate"] or "1000"))
        atomic = int((cash * rate * Decimal(UNIT)).to_integral_value(rounding=ROUND_DOWN))
        atomic = min(atomic, int(day["atomic"]))
        hold = CoinDayHold(
            organization_id=user.organization_id,
            user_id=user.id,
            earned_on=earned_on,
            pcoin_atomic=atomic,
            usdt_amount=cash,
            status="reserved",
        )
        db.add(hold)
        db.flush()
    spendable = _available(db, user, "usdttrc20")
    if spendable >= cash:
        body = request_withdrawal(db, user, "usdttrc20", cash, address, ip)
        if hold is not None and body.get("id"):
            transfer = db.get(AssetTransfer, body["id"])
            hold.transfer_id = transfer.id if transfer is not None else None
            if transfer is not None and earned_on is not None and (
                not transfer.note or transfer.note == "Investment daily profit"
            ):
                transfer.note = f"Day {earned_on.isoformat()}"
        return body
    if bool(getattr(user, "investment_project", False)):
        raise AssetError(
            400,
            "Only today's Investment profit is withdrawable while enrolled. Principal stays locked until you disable Investment and return funds.",
        )
    return queue_withdrawal(db, user, cash, address, earned_on, hold)


def release_day_hold(db: Session, transfer_id) -> None:
    rows = db.scalars(select(CoinDayHold).where(CoinDayHold.transfer_id == transfer_id, CoinDayHold.status == "reserved")).all()
    for row in rows:
        row.status = "released"


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])
