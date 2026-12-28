def _auth(client, email="pin-admin@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Pin Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token, device="phone-pin-device-01"):
    return {"Authorization": f"Bearer {token}", "X-Device-Id": device}


def test_pin_can_be_set_and_used_to_sign_in(client):
    token = _auth(client)
    headers = _headers(token)
    empty = client.get("/api/v1/auth/pin", headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["enabled"] is False

    saved = client.post(
        "/api/v1/auth/pin",
        headers=headers,
        json={"pin": "2468", "confirm_pin": "2468", "password": "Sup3rSecret12"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["enabled"] is True

    status = client.get("/api/v1/auth/pin", headers=headers)
    assert status.json()["enabled"] is True

    wrong = client.post("/api/v1/auth/pin/login", json={"pin": "0000", "device_id": "phone-pin-device-01"})
    assert wrong.status_code == 401

    login = client.post("/api/v1/auth/pin/login", json={"pin": "2468", "device_id": "phone-pin-device-01"})
    assert login.status_code == 200, login.text
    assert login.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers=_headers(login.json()["access_token"]))
    assert me.status_code == 200, me.text
    assert me.json()["email"] == "pin-admin@tradeguard.example"

    cleared = client.request(
        "DELETE",
        "/api/v1/auth/pin",
        headers=headers,
        json={"password": "Sup3rSecret12"},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["enabled"] is False
    blocked = client.post("/api/v1/auth/pin/login", json={"pin": "2468", "device_id": "phone-pin-device-01"})
    assert blocked.status_code == 401


def test_withdraw_requires_the_device_pin(client):
    token = _auth(client, email="pin-withdraw@tradeguard.example")
    headers = _headers(token, "phone-pin-device-02")
    denied = client.post(
        "/api/v1/assets/withdrawals",
        headers=headers,
        json={"currency": "usdttrc20", "amount": "1", "address": "TYh6P7x1k8mN3qR5sV7wY9zA2bC4dE6fG8", "pin": "2468"},
    )
    assert denied.status_code == 400
    assert "PIN" in denied.json()["detail"]
