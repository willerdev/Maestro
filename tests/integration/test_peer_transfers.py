from datetime import datetime, timedelta, timezone
from decimal import Decimal


def _auth(client, email, org="Peer Desk"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": org},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _member(client, admin_token, email):
    created = client.post(
        "/api/v1/users",
        headers=_headers(admin_token),
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Bea", "role": "TRADER"},
    )
    assert created.status_code == 200, created.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Sup3rSecret12"})
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def _credit_mining(email: str, atomic: int) -> None:
    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.models.chain_entities import MiningRewardLedger
    from app.models.entities import User

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email))
        db.add(
            MiningRewardLedger(
                organization_id=user.organization_id,
                user_id=user.id,
                kind="premium_accrual",
                amount_atomic=atomic,
                reference=f"peer-{email}"[:80],
                note="Test mining balance",
            )
        )
        db.commit()
    finally:
        db.close()


def _release(transfer_id: str) -> None:
    from uuid import UUID

    from app.core.database import SessionLocal
    from app.models.entities import PeerAssetTransfer

    db = SessionLocal()
    try:
        row = db.get(PeerAssetTransfer, UUID(transfer_id))
        row.available_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()


def test_mining_transfer_is_private_delayed_and_visible_to_recipient(client):
    sender_email = "peer-miner@tradeguard.example"
    recipient_email = "peer-miner-recv@tradeguard.example"
    sender = _auth(client, sender_email)
    recipient = _member(client, sender, recipient_email)
    created = client.post("/api/v1/chain/wallet", headers=_headers(sender), json={})
    assert created.status_code == 200, created.text
    _credit_mining(sender_email, 5_000_000_000)

    started = client.post(
        "/api/v1/peer-transfers",
        headers=_headers(sender),
        json={"kind": "mining", "amount": "12.5", "email": recipient_email},
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "pending"
    assert body["counterpart"] == "p***@tradeguard.example"
    assert recipient_email not in str(body)
    assert "user_id" not in body
    assert body["seconds_remaining"] > 3000

    wallet = client.get("/api/v1/chain/wallet", headers=_headers(sender))
    assert wallet.status_code == 200, wallet.text
    assert Decimal(wallet.json()["available"]) == Decimal("37.5")

    incoming = client.get("/api/v1/peer-transfers", headers=_headers(recipient))
    assert incoming.status_code == 200, incoming.text
    rows = incoming.json()["incoming"]
    assert len(rows) == 1
    assert rows[0]["direction"] == "in"
    assert rows[0]["status"] == "pending"
    assert rows[0]["amount"] == "12.5"
    assert rows[0]["counterpart"] == "p***@tradeguard.example"
    assert sender_email not in incoming.text
    assert 0 <= rows[0]["progress"] < 1

    missing = client.post(
        "/api/v1/peer-transfers",
        headers=_headers(sender),
        json={"kind": "mining", "amount": "1", "email": "nobody@tradeguard.example"},
    )
    assert missing.status_code == 400
    assert "nobody" not in missing.text

    _release(body["id"])
    arrived = client.get("/api/v1/peer-transfers", headers=_headers(recipient)).json()["incoming"][0]
    assert arrived["status"] == "completed"
    assert arrived["progress"] == 1
    received = client.get("/api/v1/chain/wallet", headers=_headers(recipient))
    assert received.status_code == 200, received.text
    assert Decimal(received.json()["available"]) == Decimal("12.5")


def test_investor_transfer_reserves_balance_until_the_hour_passes(client):
    sender_email = "peer-investor@tradeguard.example"
    recipient_email = "peer-investor-recv@tradeguard.example"
    sender = _auth(client, sender_email, org="Peer Investor")
    recipient = _member(client, sender, recipient_email)

    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.models.entities import AssetTransfer, User

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == sender_email))
        db.add(
            AssetTransfer(
                organization_id=user.organization_id,
                user_id=user.id,
                currency="usdttrc20",
                direction="deposit",
                amount=Decimal("100"),
                status="posted",
                provider_id="manual_deposit",
                note="Confirmed",
                order_id="DEPPEER100",
            )
        )
        db.commit()
    finally:
        db.close()

    for token in (sender, recipient):
        opted = client.post("/api/v1/investor-desk/consent", headers=_headers(token), json={"accepted": True, "market_mode": "real"})
        assert opted.status_code == 200, opted.text
    funded = client.post("/api/v1/investor-desk/fund", headers=_headers(sender), json={"amount": "80"})
    assert funded.status_code == 200, funded.text

    started = client.post(
        "/api/v1/peer-transfers",
        headers=_headers(sender),
        json={"kind": "investor", "amount": "25", "email": recipient_email},
    )
    assert started.status_code == 200, started.text
    held = client.get("/api/v1/investor-desk", headers=_headers(sender)).json()
    assert Decimal(held["settled_balance"]) == Decimal("55.00")
    waiting = client.get("/api/v1/investor-desk", headers=_headers(recipient)).json()
    assert Decimal(waiting["settled_balance"]) == Decimal("0")
    incoming = client.get("/api/v1/peer-transfers", headers=_headers(recipient)).json()["incoming"]
    assert incoming[0]["status"] == "pending"
    assert incoming[0]["kind"] == "investor"

    _release(started.json()["id"])
    client.get("/api/v1/peer-transfers", headers=_headers(recipient))
    received = client.get("/api/v1/investor-desk", headers=_headers(recipient)).json()
    assert Decimal(received["settled_balance"]) == Decimal("25.00")
    left = client.get("/api/v1/investor-desk", headers=_headers(sender)).json()
    assert Decimal(left["settled_balance"]) == Decimal("55.00")


def test_transfer_start_and_completion_push_both_members(client, monkeypatch):
    sender_email = "peer-push@tradeguard.example"
    recipient_email = "peer-push-recv@tradeguard.example"
    sender = _auth(client, sender_email, org="Peer Push")
    recipient = _member(client, sender, recipient_email)
    created = client.post("/api/v1/chain/wallet", headers=_headers(sender), json={})
    assert created.status_code == 200, created.text
    _credit_mining(sender_email, 5_000_000_000)
    for token, device in ((sender, "device-token-peer-sender"), (recipient, "device-token-peer-recipient")):
        saved = client.post(
            "/api/v1/notify/push-token",
            headers=_headers(token),
            json={"token": device, "platform": "android"},
        )
        assert saved.status_code == 200, saved.text
    calls = []

    def fake_send(device, title, body, **_kwargs):
        calls.append((device, title, body))
        return "sent", ""

    monkeypatch.setattr("app.services.fcm_service.push_ready", lambda: True)
    monkeypatch.setattr("app.services.fcm_service._send", fake_send)

    started = client.post(
        "/api/v1/peer-transfers",
        headers=_headers(sender),
        json={"kind": "mining", "amount": "4", "email": recipient_email},
    )
    assert started.status_code == 200, started.text
    titles = [title for _device, title, _body in calls]
    assert "Transfer started" in titles
    assert "Incoming assets" in titles
    assert recipient_email not in str(calls)
    assert sender_email not in str(calls)

    calls.clear()
    _release(started.json()["id"])
    arrived = client.get("/api/v1/peer-transfers", headers=_headers(recipient))
    assert arrived.status_code == 200, arrived.text
    titles = [title for _device, title, _body in calls]
    assert "Transfer completed" in titles
    assert "Assets received" in titles
