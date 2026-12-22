def _auth(client, email="broadcast-admin@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Broadcast Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_admin_broadcast_is_visible_to_everyone_until_cleared(client):
    token = _auth(client)
    headers = _headers(token)
    empty = client.get("/api/v1/broadcast", headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["active"] is False
    assert empty.json()["alert"] is None

    created = client.post(
        "/api/v1/users",
        headers=headers,
        json={"email": "broadcast-trader@tradeguard.example", "password": "Sup3rSecret12", "full_name": "Trader", "role": "TRADER"},
    )
    assert created.status_code == 200, created.text

    sent = client.post(
        "/api/v1/broadcast",
        headers=headers,
        json={"title": "Desk notice", "body": "Wallet deposits are open today."},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["active"] is True
    assert sent.json()["alert"]["title"] == "Desk notice"

    login = client.post("/api/v1/auth/login", json={"email": "broadcast-trader@tradeguard.example", "password": "Sup3rSecret12"})
    trader = _headers(login.json()["access_token"])
    seen = client.get("/api/v1/broadcast", headers=trader)
    assert seen.status_code == 200, seen.text
    assert seen.json()["active"] is True
    assert seen.json()["alert"]["body"] == "Wallet deposits are open today."
    blocked = client.post("/api/v1/broadcast", headers=trader, json={"title": "Nope", "body": "Traders cannot send"})
    assert blocked.status_code == 403

    inbox = client.get("/api/v1/notifications", headers=trader)
    assert inbox.status_code == 200, inbox.text
    assert any(row["title"] == "Desk notice" and row["channel"] == "in_app" for row in inbox.json())

    cleared = client.post("/api/v1/broadcast/clear", headers=headers)
    assert cleared.status_code == 200, cleared.text
    gone = client.get("/api/v1/broadcast", headers=trader)
    assert gone.json()["active"] is False
    assert gone.json()["alert"] is None
