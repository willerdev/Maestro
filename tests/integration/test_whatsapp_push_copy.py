def _auth(client, email, org="WhatsApp Desk"):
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


def test_admin_whatsapp_also_pushes_to_admin_phone(client, monkeypatch):
    admin = _auth(client, "wa-admin@tradeguard.example")
    member = _member(client, admin, "wa-member@tradeguard.example")
    assert client.post(
        "/api/v1/notify/push-token",
        headers=_headers(admin),
        json={"token": "device-token-wa-admin", "platform": "android"},
    ).status_code == 200
    assert client.post(
        "/api/v1/notify/push-token",
        headers=_headers(member),
        json={"token": "device-token-wa-member", "platform": "android"},
    ).status_code == 200

    whatsapp = []
    pushes = []

    def fake_whatsapp(db, organization_id, *, to, text, idempotency_key=""):
        whatsapp.append((to, text))
        return {"status": "queued"}

    def fake_send(device, title, body, **_kwargs):
        pushes.append((device, title, body))
        return "sent", ""

    monkeypatch.setattr("app.services.whatsapp_service.send_whatsapp", fake_whatsapp)
    monkeypatch.setattr("app.services.fcm_service.push_ready", lambda: True)
    monkeypatch.setattr("app.services.fcm_service._send", fake_send)

    from app.core.database import SessionLocal
    from app.models.entities import User
    from app.services.whatsapp_service import notify_admin_whatsapp, notify_flash_yield_whatsapp
    from sqlalchemy import select

    db = SessionLocal()
    try:
        owner = db.scalar(select(User).where(User.email == "wa-admin@tradeguard.example"))
        assert owner is not None
        text = "Wallet deposit\nUser: wa-member@tradeguard.example\nAmount: 12 USDT"
        assert notify_admin_whatsapp(db, owner.organization_id, text, idempotency_key="wa-deposit-1") is True
        assert notify_flash_yield_whatsapp(
            db,
            owner.organization_id,
            "Flash Yield deposit\nUser: wa-member@tradeguard.example\nAmount: 8 USDT",
            idempotency_key="fy-deposit-1",
        ) is True
        db.commit()
    finally:
        db.close()

    assert whatsapp
    devices = {row[0] for row in pushes}
    assert "device-token-wa-admin" in devices
    assert "device-token-wa-member" not in devices
    titles = {row[1] for row in pushes}
    assert "Wallet deposit" in titles
    assert "Flash Yield deposit" in titles
