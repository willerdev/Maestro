def _auth(client, email="inbox-admin@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Inbox Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_whatsapp_and_telegram_sends_appear_in_inbox(client, monkeypatch):
    token = _auth(client)
    headers = _headers(token)
    saved = client.put("/api/v1/notify/prefs", headers=headers, json={"phone": "+254700000099"})
    assert saved.status_code == 200, saved.text

    def fake_send(db, organization_id, *, to, text, idempotency_key=""):
        return {"status": "queued"}

    monkeypatch.setattr("app.services.notify_pref_service.send_whatsapp", fake_send)
    monkeypatch.setattr(
        "app.services.telegram_notice_service._telegram",
        lambda token, method, payload=None: {"ok": True},
    )

    from app.core.database import SessionLocal
    from app.models.entities import User, UserTelegramNotice
    from app.services.notify_pref_service import notify_deposit_credited
    from app.services.telegram_notice_service import notify_user
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "inbox-admin@tradeguard.example"))
        assert user is not None
        from app.core.encryption import encrypt_json

        nonce, ciphertext = encrypt_json({"api_hash": "hashhash", "bot_token": "123456:ABCDEFGHIJKLMNOPQRSTUV"})
        db.add(
            UserTelegramNotice(
                user_id=user.id,
                organization_id=user.organization_id,
                app_id="123456",
                chat_id="99887766",
                secret_nonce=nonce,
                secret_ciphertext=ciphertext,
                enabled=True,
            )
        )
        db.flush()
        assert notify_deposit_credited(db, user.id, "18", "USDT", transfer_id="inbox-1") is True
        assert notify_user(db, user.id, "Account update: 18 USDT was added to the wallet.") is True
        db.commit()
    finally:
        db.close()

    listed = client.get("/api/v1/notifications", headers=headers)
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    channels = {row["channel"] for row in rows}
    assert "whatsapp" in channels
    assert "telegram" in channels
    whatsapp = next(row for row in rows if row["channel"] == "whatsapp")
    assert whatsapp["title"] == "Deposit credited"
    assert "18" in whatsapp["body"]
    assert whatsapp["created_at"]
    assert whatsapp["deliveries"]
    telegram = next(row for row in rows if row["channel"] == "telegram")
    assert telegram["title"] == "Account update"
    marked = client.post(f"/api/v1/notifications/{whatsapp['id']}/read", headers=headers)
    assert marked.status_code == 200, marked.text
    again = client.get("/api/v1/notifications", headers=headers)
    read_row = next(row for row in again.json() if row["id"] == whatsapp["id"])
    assert read_row["read_at"]
