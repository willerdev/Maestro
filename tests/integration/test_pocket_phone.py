REAL_FRAME = '42["auth",{"session":"kp8c3a2bd1ets0mqjvrsvjrdgv","isDemo":0,"uid":91974731,"platform":2}]'
DEMO_FRAME = '42["auth",{"session":"kp8c3a2bd1ets0mqjvrsvjrdgv","isDemo":1,"uid":91974731,"platform":2}]'
BALANCE_FRAME = '42["updateBalance",{"balance":150.25,"currency":"USD","isDemo":0}]'


def _auth(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "pocket@tradeguard.example", "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Pocket"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _live(monkeypatch):
    def fake_read(ssid, is_demo, uid="", url=""):
        return {"balance": "80.00" if is_demo else "150.25", "currency": "USD", "uid": uid or "91974731", "deals": []}

    monkeypatch.setattr("app.services.pocket_phone.read_session", fake_read)
    monkeypatch.setattr("app.connectors.pocketoption.read_session", fake_read)


def test_phone_session_rejects_a_frame_that_is_not_a_login(client):
    headers = _auth(client)
    response = client.post(
        "/api/v1/connections/pocketoption/session",
        headers=headers,
        json={"mode": "real", "frames": ["40", "not-a-session"]},
    )
    assert response.status_code == 400
    assert "session" not in response.text.lower() or "Sign in" in response.text


def test_phone_session_returns_the_book_without_the_secret(client, monkeypatch):
    headers = _auth(client)
    _live(monkeypatch)
    response = client.post(
        "/api/v1/connections/pocketoption/session",
        headers=headers,
        json={"mode": "real", "frames": [REAL_FRAME, BALANCE_FRAME]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "captured"
    assert body["uid"] == "91974731"
    assert body["real"]["balance"] == "150.25"
    dumped = response.text
    assert "kp8c3a2bd1ets0mqjvrsvjrdgv" not in dumped
    assert "real_ssid" not in dumped
    assert "demo_ssid" not in dumped


def test_phone_frames_save_a_pocket_account_without_chrome(client, monkeypatch):
    headers = _auth(client)
    _live(monkeypatch)
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "display_name": "Pocket Option",
            "connection_method": "pocketoption",
            "credentials": {
                "pocket_mode": "real",
                "options_platform": "pocketoption",
                "pocket_frames": [REAL_FRAME, DEMO_FRAME, BALANCE_FRAME],
            },
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["connection_method"] == "pocketoption"
    assert body["account_number"] == "91974731"
    assert "kp8c3a2bd1ets0mqjvrsvjrdgv" not in created.text
    account_id = body["id"]

    replaced = client.post(
        f"/api/v1/accounts/{account_id}/pocketoption/session",
        headers=headers,
        json={"mode": "demo", "frames": [DEMO_FRAME, REAL_FRAME]},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["pocket"]["mode"] == "demo"
    assert "kp8c3a2bd1ets0mqjvrsvjrdgv" not in replaced.text

    placed = {}

    def fake_open(self, credentials, symbol, side, amount, duration):
        placed["side"] = side
        placed["symbol"] = symbol
        placed["amount"] = str(amount)
        placed["duration"] = duration
        return {"ok": True, "ticket": "po-1", "price": "1.10", "message": "opened"}

    monkeypatch.setattr("app.connectors.pocketoption.PocketOptionConnector.open_binary", fake_open)
    order = client.post(
        f"/api/v1/accounts/{account_id}/orders",
        headers=headers,
        json={"action": "open", "symbol": "EURUSD", "side": "buy", "volume": "10", "duration": 60},
    )
    assert order.status_code == 400, order.text
    assert "strategy" in order.json()["detail"].lower()
    assert placed == {}

    started = client.post(
        f"/api/v1/accounts/{account_id}/pocketoption/bot/activate",
        headers=headers,
        json={"asset": "EURUSD", "ma_period": 20, "expiry_seconds": 60, "base_stake": "10", "recovery": "martingale", "multiplier": "2", "gale_limit": 3},
    )
    assert started.status_code == 200, started.text
    assert started.json()["active"] is True
    assert started.json()["refresh_seconds"] == 30
    stopped = client.post(f"/api/v1/accounts/{account_id}/pocketoption/bot/stop", headers=headers)
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["active"] is False
