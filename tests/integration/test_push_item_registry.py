def _auth(client, email="push-registry@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Registry Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_unchanged_push_item_is_not_sent_again(client, monkeypatch):
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    saved = client.post(
        "/api/v1/notify/push-token",
        headers=headers,
        json={"token": "device-token-registry-1", "platform": "android"},
    )
    assert saved.status_code == 200, saved.text
    calls = []

    def fake_send(device, title, body, **_kwargs):
        calls.append((title, body, _kwargs.get("item_key"), _kwargs.get("fingerprint")))
        return "sent", ""

    monkeypatch.setattr("app.services.fcm_service.push_ready", lambda: True)
    monkeypatch.setattr("app.services.fcm_service._send", fake_send)

    from app.core.database import SessionLocal
    from app.models.entities import User
    from app.services.event_push_service import notify_deposit_done
    from app.services.fcm_service import push_user_notice
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "push-registry@tradeguard.example"))
        assert user is not None
        assert notify_deposit_done(db, user.id, "15", "USDT", transfer_id="dep-1") is True
        assert notify_deposit_done(db, user.id, "15", "USDT", transfer_id="dep-1") is False
        assert notify_deposit_done(db, user.id, "15", "USDT", transfer_id="dep-2") is True
        assert push_user_notice(db, user.id, "Flash Yield progress", "Current: 10 USDT", item_key="fy-progress:1") is True
        assert push_user_notice(db, user.id, "Flash Yield progress", "Current: 10 USDT", item_key="fy-progress:1") is False
        assert push_user_notice(db, user.id, "Flash Yield progress", "Current: 12 USDT", item_key="fy-progress:1") is True
        db.commit()
    finally:
        db.close()

    assert len(calls) == 4
    listed = client.get("/api/v1/notify/pushed", headers=headers)
    assert listed.status_code == 200, listed.text
    keys = {row["item_key"] for row in listed.json()}
    assert "deposit-done:dep-1" in keys
    assert "deposit-done:dep-2" in keys
    progress = next(row for row in listed.json() if row["item_key"] == "fy-progress:1")
    assert "12 USDT" in progress["body"]
