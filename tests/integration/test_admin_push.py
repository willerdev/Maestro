def _auth(client, email, org="Owner Desk"):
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


def test_owner_sees_versions_and_sends_one_person_a_push(client, monkeypatch):
    owner = _auth(client, "willeratmit12@gmail.com")
    other = _auth(client, "other-admin@tradeguard.example", org="Other Desk")
    member = _member(client, owner, "phone-user@tradeguard.example")

    denied = client.get("/api/v1/admin/app-users", headers=_headers(other))
    assert denied.status_code == 403

    reported = client.post(
        "/api/v1/notify/app-version",
        headers=_headers(member),
        json={"version": "1.1.18", "version_code": 29, "platform": "android"},
    )
    assert reported.status_code == 200, reported.text

    listed = client.get("/api/v1/admin/app-users", headers=_headers(owner))
    assert listed.status_code == 200, listed.text
    body = listed.json()
    person = next(row for row in body["users"] if row["email"] == "phone-user@tradeguard.example")
    assert person["version"] == "1.1.18"
    assert person["version_code"] == 29
    assert person["status"] == "older"
    assert person["push_ready"] is False

    saved = client.post(
        "/api/v1/notify/push-token",
        headers=_headers(member),
        json={"token": "device-token-owner-target", "platform": "android"},
    )
    assert saved.status_code == 200, saved.text

    calls = []

    def fake_send(device, title, text, **_kwargs):
        calls.append((device, title, text))
        return "sent", ""

    monkeypatch.setattr("app.services.fcm_service.push_ready", lambda: True)
    monkeypatch.setattr("app.services.fcm_service._send", fake_send)

    blocked = client.post(
        "/api/v1/admin/push",
        headers=_headers(other),
        json={"email": "phone-user@tradeguard.example", "title": "Hello", "body": "Only the owner can send this."},
    )
    assert blocked.status_code == 403

    sent = client.post(
        "/api/v1/admin/push",
        headers=_headers(owner),
        json={"email": "phone-user@tradeguard.example", "title": "Wallet note", "body": "Please open Maestro."},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["sent"] is True
    assert calls == [("device-token-owner-target", "Wallet note", "Please open Maestro.")]

    listed = client.get("/api/v1/admin/app-users", headers=_headers(owner)).json()
    person = next(row for row in listed["users"] if row["email"] == "phone-user@tradeguard.example")
    assert person["push_ready"] is True
