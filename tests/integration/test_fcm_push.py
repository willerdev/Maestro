def _auth(client, email="push-admin@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Push Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_push_token_requires_login(client):
    denied = client.post("/api/v1/notify/push-token", json={"token": "device-token-value-123456", "platform": "android"})
    assert denied.status_code == 401


def test_push_token_is_saved_for_this_login_only(client):
    token = _auth(client)
    headers = _headers(token)
    short = client.post("/api/v1/notify/push-token", headers=headers, json={"token": "short", "platform": "android"})
    assert short.status_code == 400

    saved = client.post(
        "/api/v1/notify/push-token",
        headers=headers,
        json={"token": "device-token-value-123456", "platform": "android"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["saved"] is True
    assert "private_key" not in saved.text

    other = _auth(client, "push-other@tradeguard.example")
    moved = client.post(
        "/api/v1/notify/push-token",
        headers=_headers(other),
        json={"token": "device-token-value-123456", "platform": "android"},
    )
    assert moved.status_code == 200, moved.text

    removed = client.delete("/api/v1/notify/push-token?token=device-token-value-123456", headers=_headers(other))
    assert removed.status_code == 200, removed.text

    missing = client.post("/api/v1/notify/push/test", headers=_headers(other))
    assert missing.status_code == 400
    assert "FIREBASE_SERVICE_ACCOUNT_JSON" in missing.json()["detail"] or "Allow notifications" in missing.json()["detail"]


def test_push_test_sends_through_fcm(client, monkeypatch):
    token = _auth(client, "push-ready@tradeguard.example")
    headers = _headers(token)
    saved = client.post(
        "/api/v1/notify/push-token",
        headers=headers,
        json={"token": "device-token-value-abcdef", "platform": "android"},
    )
    assert saved.status_code == 200, saved.text

    monkeypatch.setattr("app.services.fcm_service.push_ready", lambda: True)
    monkeypatch.setattr("app.services.fcm_service._send", lambda token, title, body, **_kwargs: ("sent", ""))

    sent = client.post("/api/v1/notify/push/test", headers=headers)
    assert sent.status_code == 200, sent.text
    assert sent.json()["sent"] is True

    listed = client.get("/api/v1/notifications", headers=headers)
    assert listed.status_code == 200, listed.text
    push = next(row for row in listed.json() if row["channel"] == "push")
    assert push["title"] == "Maestro notification test"
    assert push["status"] == "sent"
    assert push["deliveries"][0]["provider"] == "fcm"


def test_account_notice_also_pushes_once(client, monkeypatch):
    token = _auth(client, "push-notice@tradeguard.example")
    headers = _headers(token)
    client.post(
        "/api/v1/notify/push-token",
        headers=headers,
        json={"token": "device-token-value-notice1", "platform": "android"},
    )
    calls = []

    def fake_send(device, title, body, **_kwargs):
        calls.append((device, title, body))
        return "sent", ""

    monkeypatch.setattr("app.services.fcm_service.push_ready", lambda: True)
    monkeypatch.setattr("app.services.fcm_service._send", fake_send)

    from app.core.database import SessionLocal
    from app.models.entities import User
    from app.services.notify_pref_service import notify_user
    from app.services.telegram_notice_service import notify_user as telegram_notice
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "push-notice@tradeguard.example"))
        assert user is not None
        text = "Account update: 12 USDT was added to the wallet."
        telegram_notice(db, user.id, text)
        notify_user(db, user.id, "Deposit credited", "Your deposit of 12 USDT is in your wallet and available to use.")
        db.commit()
    finally:
        db.close()

    assert len(calls) == 2
    assert calls[0][0] == "device-token-value-notice1"
    listed = client.get("/api/v1/notifications", headers=headers)
    channels = {row["channel"] for row in listed.json()}
    assert "push" in channels
