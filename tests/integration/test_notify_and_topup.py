from decimal import Decimal


def _auth(client, email="notify-admin@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Notify Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_notify_prefs_save_phone_and_trade_alerts(client):
    token = _auth(client)
    headers = _headers(token)
    empty = client.get("/api/v1/notify/prefs", headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["phone"] == ""
    assert empty.json()["whatsapp_ready"] is False
    bad = client.put("/api/v1/notify/prefs", headers=headers, json={"phone": "12"})
    assert bad.status_code == 400
    saved = client.put(
        "/api/v1/notify/prefs",
        headers=headers,
        json={"phone": "+254712345678", "trade_alerts": True},
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["phone"] == "+254712345678"
    assert body["whatsapp_alerts"] is True
    assert body["trade_alerts"] is True
    assert body["whatsapp_ready"] is True


def test_deposit_whatsapp_text_has_no_approval_step(client, monkeypatch):
    token = _auth(client, email="deposit-note@tradeguard.example")
    headers = _headers(token)
    saved = client.put("/api/v1/notify/prefs", headers=headers, json={"phone": "+254700000001"})
    assert saved.status_code == 200, saved.text
    sent = []

    def fake_send(db, organization_id, *, to, text, idempotency_key=""):
        sent.append({"to": to, "text": text})
        return {"status": "queued"}

    monkeypatch.setattr("app.services.notify_pref_service.send_whatsapp", fake_send)
    from app.core.database import SessionLocal
    from app.models.entities import User
    from app.services.notify_pref_service import notify_deposit_credited
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "deposit-note@tradeguard.example"))
        assert user is not None
        assert notify_deposit_credited(db, user.id, "40", "usdttrc20", transfer_id="tx-1") is True
    finally:
        db.close()
    assert sent
    assert sent[0]["to"] == "+254700000001"
    assert "available to use" in sent[0]["text"]
    assert "admin" not in sent[0]["text"].lower()
    assert "approv" not in sent[0]["text"].lower()


def test_email_alerts_send_deposit_notice(client, monkeypatch):
    token = _auth(client, email="email-note@tradeguard.example")
    headers = _headers(token)
    monkeypatch.setattr("app.services.notify_pref_service.email_credentials", lambda db, org: ("re_test_key_123456", "Maestro <noreply@maestroinvestments.com>"))
    saved = client.put("/api/v1/notify/prefs", headers=headers, json={"email_alerts": True, "trade_alerts": True})
    assert saved.status_code == 200, saved.text
    assert saved.json()["email_alerts"] is True
    mailed = []

    class FakeMailer:
        last_error = ""

        def send(self, to, subject, body, *, api_key="", sender=""):
            mailed.append({"to": to, "subject": subject, "body": body, "sender": sender})
            return "sent"

    monkeypatch.setattr("app.services.notify_pref_service.Mailer", FakeMailer)
    from app.core.database import SessionLocal
    from app.models.entities import User
    from app.services.notify_pref_service import notify_deposit_credited
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "email-note@tradeguard.example"))
        assert user is not None
        assert notify_deposit_credited(db, user.id, "25", "USDT", transfer_id="tx-mail") is True
    finally:
        db.close()
    assert mailed
    assert mailed[0]["to"] == "email-note@tradeguard.example"
    assert "Deposit" in mailed[0]["subject"]
    assert "25" in mailed[0]["body"]
    assert "maestroinvestments.com" in mailed[0]["sender"]

    test = client.post("/api/v1/notify/email/test", headers=headers)
    assert test.status_code == 200, test.text
    assert test.json()["sent"] is True


def _probe(method, credentials):
    return {
        "ok": True,
        "status": "connected",
        "error_code": "",
        "detail": "",
        "region": "london",
        "metaapi_account_id": "account-id-1",
        "account": {
            "display_name": "Live book",
            "account_number": "550011",
            "broker": "Example",
            "server": "Example-Live",
            "currency": "USD",
            "leverage": "100",
            "balance": "10000",
            "equity": "10000",
            "margin": "0",
            "free_margin": "10000",
            "margin_level": None,
        },
    }


def _position():
    from datetime import datetime, timezone

    from app.connectors.normalize import normalize_position

    return normalize_position(
        {
            "ticket": "9001",
            "symbol": "EURUSD",
            "side": "buy",
            "volume": "0.10",
            "entry_price": "1.10000",
            "current_price": "1.10100",
            "profit": "10",
        }
    )


def test_partial_close_sends_a_smaller_volume(client, monkeypatch):
    token = _auth(client, email="partial@tradeguard.example")
    headers = _headers(token)
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value-long", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    account_id = created.json()["id"]
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", lambda self, credentials: [_position()])
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_account", lambda self, credentials: None)
    listed = client.get("/api/v1/trades", headers=headers)
    assert listed.status_code == 200, listed.text
    sent = []

    def trade(self, credentials, body):
        sent.append(body)
        return {"ok": True, "numeric_code": 10009, "message": "done", "order_id": "8", "position_id": "9001", "string_code": "DONE"}

    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.trade", trade)
    too_much = client.post(
        f"/api/v1/accounts/{account_id}/orders",
        headers=headers,
        json={"action": "partial", "ticket": "9001", "volume": "0.10"},
    )
    assert too_much.status_code == 400
    response = client.post(
        f"/api/v1/accounts/{account_id}/orders",
        headers=headers,
        json={"action": "partial", "ticket": "9001", "volume": "0.04"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["sent"] is True
    assert sent[0]["actionType"] == "POSITION_PARTIAL"
    assert sent[0]["positionId"] == "9001"
    assert Decimal(str(sent[0]["volume"])) == Decimal("0.04")


def test_flash_yield_topup_adds_to_the_open_path(client, monkeypatch):
    token = _auth(client, email="fy-topup@tradeguard.example")
    headers = _headers(token)
    me = client.get("/api/v1/auth/me", headers=headers).json()
    credited = client.post(
        f"/api/v1/users/{me['id']}/wallet",
        headers=headers,
        json={"amount": "400", "currency": "usdttrc20", "purpose": "earnings"},
    )
    assert credited.status_code == 200, credited.text
    opened = client.post("/api/v1/flash-yield/open", headers=headers, json={"amount": "100"})
    assert opened.status_code == 200, opened.text
    from datetime import datetime

    ends = datetime.fromisoformat(opened.json()["position"]["ends_at"])
    topped = client.post("/api/v1/flash-yield/topup", headers=headers, json={"amount": "100"})
    assert topped.status_code == 200, topped.text
    position = topped.json()["position"]
    assert Decimal(position["principal"]) == Decimal("200")
    assert datetime.fromisoformat(position["ends_at"]) == ends
    desk = client.get("/api/v1/flash-yield", headers=headers)
    assert desk.status_code == 200, desk.text
    labels = [row["label"] for row in desk.json()["transactions"]]
    assert "Top-up from wallet" in labels
