from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.chain_entities import ChainConversion, ChainConversionSettings, ChainWallet, MiningRewardLedger
from app.models.entities import AssetTransfer, CoinDayHold, PendingDeduction
from app.services.asset_service import _available, _position
from app.services.day_wallet_service import open_day_wallets
from app.services.pending_service import pending_journal, remember_operating_gap


def test_available_stays_at_zero_when_charges_exceed_funds():
    user = SimpleNamespace(id=uuid4(), organization_id=uuid4())
    db = MagicMock()
    db.scalars.return_value.all.return_value = [
        SimpleNamespace(direction="deposit", status="posted", amount=Decimal("10")),
        SimpleNamespace(direction="expense", status="posted", amount=Decimal("25")),
    ]
    assert _position(db, user, "usdttrc20") == Decimal("-15")
    assert _available(db, user, "usdttrc20") == Decimal("0")


def test_shortfall_is_a_pending_journal_line():
    engine = create_engine("sqlite://")
    for table in (AssetTransfer, PendingDeduction, CoinDayHold):
        table.__table__.create(engine)
    db = Session(engine)
    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), email="miner@example.com")
    db.add(
        AssetTransfer(
            organization_id=user.organization_id,
            user_id=user.id,
            currency="usdttrc20",
            direction="deposit",
            amount=Decimal("10"),
            status="posted",
        )
    )
    db.add(
        AssetTransfer(
            organization_id=user.organization_id,
            user_id=user.id,
            currency="usdttrc20",
            direction="expense",
            amount=Decimal("40"),
            status="posted",
        )
    )
    cycle = SimpleNamespace(id=uuid4(), target=Decimal("500"), collected=Decimal("40"))
    remember_operating_gap(db, user, cycle)
    db.commit()
    journal = pending_journal(db, user)
    reasons = [line["reason"] for line in journal["lines"]]
    assert "Posted charges waiting for funds" in reasons
    assert "Operating expense" in reasons
    assert _available(db, user, "usdttrc20") == Decimal("0")


def test_open_day_wallet_keeps_unconverted_coin():
    engine = create_engine("sqlite://")
    for table in (MiningRewardLedger, ChainWallet, ChainConversion, ChainConversionSettings, PendingDeduction, CoinDayHold):
        table.__table__.create(engine)
    db = Session(engine)
    user = SimpleNamespace(id=uuid4(), organization_id=uuid4())
    db.add(
        MiningRewardLedger(
            organization_id=user.organization_id,
            user_id=user.id,
            amount_atomic=320_000 * 100_000_000,
            reference="EMMA20261117",
            created_at=datetime(2026, 11, 17, 12, tzinfo=timezone.utc),
        )
    )
    db.commit()
    days = open_day_wallets(db, user)
    assert [row["date"] for row in days] == ["2026-11-17"]
    assert days[0]["usdt"] == "320.00"
