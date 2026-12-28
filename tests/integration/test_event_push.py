from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.entities import Account, AccountGrant, AppUpdatePush, Position, User
from app.services.event_push_service import (
    announce_app_update,
    announce_closed_level,
    notify_deposit_done,
    notify_investor_daily,
    notify_withdraw_approved,
    tick_closed_app_notices,
)


def _auth(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Event Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _ready(client, monkeypatch, email, token):
    access = _auth(client, email)
    saved = client.post(
        "/api/v1/notify/push-token",
        headers={"Authorization": f"Bearer {access}"},
        json={"token": token, "platform": "android"},
    )
    assert saved.status_code == 200, saved.text
    calls = []

    def fake_send(device, title, body, **_kwargs):
        calls.append((title, body))
        return "sent", ""

    monkeypatch.setattr("app.services.fcm_service.push_ready", lambda: True)
    monkeypatch.setattr("app.services.fcm_service._send", fake_send)
    return calls


def test_wallet_and_investor_events_push(client, monkeypatch):
    calls = _ready(client, monkeypatch, "event-wallet@tradeguard.example", "device-token-event-wallet")
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "event-wallet@tradeguard.example"))
        assert user is not None
        assert notify_withdraw_approved(db, user.id, "12.50", "usdttrc20")
        assert notify_deposit_done(db, user.id, "40", "USDT")
        assert notify_investor_daily(db, user.id, "10.00", "2026-12-25")
        db.commit()
    finally:
        db.close()
    titles = [title for title, _body in calls]
    assert titles == ["Withdraw approved", "Deposit done", "Investor daily credit"]
    assert "12.50 USDT" in calls[0][1]
    assert "Deposit done" == calls[1][0]


def test_metaapi_stop_and_target_push_once(client, monkeypatch):
    calls = _ready(client, monkeypatch, "event-trade@tradeguard.example", "device-token-event-trade")
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "event-trade@tradeguard.example"))
        account = Account(
            organization_id=user.organization_id,
            display_name="Meta",
            broker="Demo",
            server="Demo",
            account_number=str(uuid4())[:8],
            connection_method="metaapi",
        )
        db.add(account)
        db.flush()
        db.add(AccountGrant(account_id=account.id, user_id=user.id))
        stop = Position(
            account_id=account.id,
            ticket="1001",
            symbol="EURUSD",
            side="buy",
            volume=Decimal("0.10"),
            entry_price=Decimal("1.1000"),
            current_price=Decimal("1.0850"),
            stop_loss=Decimal("1.0850"),
            take_profit=Decimal("1.1300"),
            status="closed",
        )
        target = Position(
            account_id=account.id,
            ticket="1002",
            symbol="EURUSD",
            side="sell",
            volume=Decimal("0.20"),
            entry_price=Decimal("1.1000"),
            current_price=Decimal("1.0700"),
            stop_loss=Decimal("1.1200"),
            take_profit=Decimal("1.0700"),
            status="closed",
        )
        db.add(stop)
        db.add(target)
        db.flush()
        assert announce_closed_level(db, account, stop) == "sl"
        assert announce_closed_level(db, account, stop) == ""
        assert announce_closed_level(db, account, target) == "tp"
        stale = Position(
            account_id=account.id,
            ticket="1003",
            symbol="XAUUSD",
            side="buy",
            volume=Decimal("0.02"),
            entry_price=Decimal("3614.00"),
            current_price=Decimal("3612.90"),
            stop_loss=Decimal("3607.11"),
            take_profit=None,
            status="closed",
        )
        db.add(stale)
        db.flush()
        assert (
            announce_closed_level(
                db,
                account,
                stale,
                deals=[{"positionId": "1003", "entryType": "DEAL_ENTRY_OUT", "reason": "DEAL_REASON_SL", "price": "3607.11"}],
            )
            == "sl"
        )
        db.commit()
    finally:
        db.close()
    titles = [title for title, _body in calls]
    assert titles == ["Stop loss hit", "Take profit hit", "Stop loss hit"]
    assert "3607.11" in calls[2][1]


def test_published_update_pushes_once(client, monkeypatch):
    calls = _ready(client, monkeypatch, "event-update@tradeguard.example", "device-token-event-update")
    db = SessionLocal()
    try:
        first = announce_app_update(db)
        import app.services.event_push_service as event_push

        event_push._update_checked_at = 0
        second = announce_app_update(db)
        db.commit()
        saved = db.scalar(select(AppUpdatePush))
    finally:
        db.close()
    assert first >= 1
    assert second == 0
    assert saved is not None
    assert any(title == "Update available" and "Maestro" in body for title, body in calls)


def test_closed_app_tick_runs_without_metaapi_accounts(client, monkeypatch):
    _ready(client, monkeypatch, "event-tick@tradeguard.example", "device-token-event-tick")
    db = SessionLocal()
    try:
        tick_closed_app_notices(db)
        db.commit()
    finally:
        db.close()
