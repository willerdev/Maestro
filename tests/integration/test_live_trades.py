from decimal import Decimal

from datetime import datetime, timezone

from app.connectors.normalize import normalize_position
from app.connectors.types import NormalizedAccount, NormalizedQuote
from app.services.live_trades import clear_meta_throttle


def _auth(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "book@tradeguard.example", "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _probe(method, credentials):
    assert credentials["token"] == "metaapi-token-value"
    return {
        "ok": True,
        "status": "connected",
        "error_code": "",
        "detail": "",
        "region": "london",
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


def _position(ticket: str) -> object:
    return normalize_position(
        {
            "ticket": ticket,
            "symbol": "EURUSD",
            "side": "buy",
            "volume": "0.10",
            "entry_price": "1.10000",
            "current_price": "1.10100",
            "profit": "10",
            "magic_number": 51001,
        }
    )


def test_open_trades_come_from_the_connected_terminal(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    webhook = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"display_name": "Webhook", "account_number": "1", "connection_method": "webhook"},
    )
    assert webhook.status_code == 200, webhook.text
    live = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert live.status_code == 200, live.text
    books = [[_position("9001")], []]

    def fetch(self, credentials):
        assert credentials["token"] == "metaapi-token-value"
        return books.pop(0)

    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", fetch)
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_account", lambda self, credentials: None)
    first = client.get("/api/v1/trades", headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    assert len(body["trades"]) == 1
    assert body["trades"][0]["symbol"] == "EURUSD"
    assert body["trades"][0]["account_name"] == "Live book"
    assert body["trades"][0]["ticket"] == "9001"
    assert "metaapi-token-value" not in first.text
    assert first.json()["trades"][0]["swap"] == "0.00"
    clear_meta_throttle()
    second = client.get("/api/v1/trades", headers=headers)
    assert second.json()["trades"] == []


def test_a_failed_terminal_read_keeps_the_last_open_trades(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    calls = {"n": 0}

    def fetch(self, credentials, refresh=False):
        calls["n"] += 1
        if calls["n"] == 1:
            return [_position("9002")]
        raise RuntimeError("terminal timeout")

    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", fetch)
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_account", lambda self, credentials: None)
    first = client.get("/api/v1/trades", headers=headers)
    assert first.json()["trades"][0]["ticket"] == "9002"
    clear_meta_throttle()
    second = client.get("/api/v1/trades", headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["trades"][0]["ticket"] == "9002"
    assert second.json()["errors"][0]["detail"] == "terminal timeout"


def test_account_page_sync_refreshes_price_and_equity(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    account_id = created.json()["id"]
    quotes = iter(["1.10100", "1.10420"])
    profits = iter(["10", "42.5"])
    equities = iter(["10000", "10032.50"])

    def fetch(self, credentials):
        return [
            normalize_position(
                {
                    "ticket": "9003",
                    "symbol": "EURUSD",
                    "side": "buy",
                    "volume": "0.10",
                    "entry_price": "1.10000",
                    "current_price": next(quotes),
                    "profit": next(profits),
                }
            )
        ]

    def account(self, credentials):
        equity = next(equities)
        return NormalizedAccount(
            balance=Decimal("10000"),
            equity=Decimal(equity),
            margin=Decimal("20"),
            free_margin=Decimal("9980"),
            margin_level=Decimal("50000"),
            currency="USD",
        )

    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", fetch)
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_account", account)
    first = client.get(f"/api/v1/accounts/{account_id}?sync=1", headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["equity"] == "10010.00"
    assert first.json()["positions"][0]["current_price"] == "1.101"
    assert first.json()["positions"][0]["floating_pl"] == "10.00"
    clear_meta_throttle()
    second = client.get(f"/api/v1/accounts/{account_id}?sync=1", headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["equity"] == "10032.50"
    assert second.json()["positions"][0]["current_price"] == "1.1042"
    assert second.json()["positions"][0]["floating_pl"] == "42.50"


def test_flash_yield_is_not_reported_as_a_trade_sync_error(client, monkeypatch):
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"display_name": "Flash Yield", "account_number": "flash", "connection_method": "flash_yield", "credentials": {"accepted_terms": True}},
    )
    assert created.status_code == 200, created.text
    listed = client.get("/api/v1/trades", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["errors"] == []
    assert "cannot read open trades" not in listed.text


def test_trades_refresh_returns_the_live_account_balance(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", lambda self, credentials: [])
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.fetch_account",
        lambda self, credentials: NormalizedAccount(
            balance=Decimal("200"),
            equity=Decimal("200"),
            margin=Decimal("0"),
            free_margin=Decimal("200"),
            margin_level=None,
            currency="USD",
        ),
    )
    refreshed = client.post("/api/v1/trades/refresh", headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    body = refreshed.json()
    assert body["accounts"][0]["balance"] == "200.00"
    assert body["accounts"][0]["equity"] == "200.00"
    assert body["synced_at"]


def test_metaapi_billing_error_is_shown_on_the_trade_book(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", lambda self, credentials: [])

    def unpaid(self, credentials):
        raise RuntimeError("MetaAPI billing or access problem: Please top up")

    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_account", unpaid)
    listed = client.get("/api/v1/trades", headers=headers)
    assert listed.status_code == 200, listed.text
    assert "billing or access" in listed.json()["errors"][0]["detail"]
    assert listed.json()["accounts"][0]["sync_error"]


def test_unconfirmed_zero_balance_keeps_the_last_known_amount(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", lambda self, credentials: [])
    books = [
        NormalizedAccount(balance=Decimal("1058.33"), equity=Decimal("1058.33"), margin=Decimal("0"), free_margin=Decimal("1058.33"), margin_level=None, currency="USD"),
        NormalizedAccount(balance=Decimal("0"), equity=Decimal("0"), margin=Decimal("0"), free_margin=Decimal("0"), margin_level=None, currency="USD"),
    ]
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_account", lambda self, credentials: books.pop(0))
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.connection_snapshot",
        lambda self, credentials, client=None, read_info=True: {"ok": False, "detail": "MetaAPI could not confirm the broker balance"},
    )
    first = client.post("/api/v1/trades/refresh", headers=headers)
    assert first.json()["accounts"][0]["balance"] == "1058.33"
    second = client.post("/api/v1/trades/refresh", headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["accounts"][0]["balance"] == "1058.33"
    assert second.json()["errors"]


def test_stale_metaapi_zero_is_rebuilt_from_deal_history(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    monkeypatch.setattr("app.connectors.metaapi.MetaApiConnector.fetch_positions", lambda self, credentials, refresh=False: [])
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.fetch_account",
        lambda self, credentials, refresh=False: NormalizedAccount(
            balance=Decimal("0"),
            equity=Decimal("0"),
            margin=Decimal("0"),
            free_margin=Decimal("0"),
            margin_level=None,
            currency="USD",
        ),
    )
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.fetch_deals",
        lambda self, credentials, start, end: [
            {"time": "2026-12-28T21:39:29.086Z", "type": "DEAL_TYPE_BALANCE", "profit": "198.45"},
            {
                "time": "2026-12-28T21:52:08.609Z",
                "type": "DEAL_TYPE_SELL",
                "entryType": "DEAL_ENTRY_IN",
                "positionId": "555001",
                "symbol": "XAUUSD",
                "volume": "0.01",
                "price": "3593.69",
                "profit": "0",
            },
        ],
    )
    listed = client.post("/api/v1/trades/refresh", headers=headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["accounts"][0]["balance"] == "198.45"
    assert body["accounts"][0]["equity"] == "198.45"
    assert body["trades"][0]["ticket"] == "555001"
    assert body["trades"][0]["symbol"] == "XAUUSD"
    assert body["trades"][0]["direction"] == "sell"


def test_live_trades_marks_open_profit_from_quotes(client, monkeypatch):
    monkeypatch.setattr("app.services.account_service.probe_connection", _probe)
    token = _auth(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"connection_method": "metaapi", "credentials": {"token": "metaapi-token-value", "metaapi_account_id": "account-id-1"}},
    )
    assert created.status_code == 200, created.text
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.fetch_positions",
        lambda self, credentials, refresh=False: [
            normalize_position(
                {
                    "ticket": "777001",
                    "symbol": "Volatility 15 (1s) Index",
                    "side": "sell",
                    "volume": "0.2",
                    "entry_price": "13844.999",
                    "current_price": "13844.999",
                    "profit": "0",
                }
            )
        ],
    )
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.fetch_account",
        lambda self, credentials, refresh=False: NormalizedAccount(
            balance=Decimal("196.13"),
            equity=Decimal("196.13"),
            margin=Decimal("0"),
            free_margin=Decimal("196.13"),
            margin_level=None,
            currency="USD",
        ),
    )
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.fetch_quote",
        lambda self, credentials, symbol, timeout=None: NormalizedQuote(
            symbol=symbol,
            bid=Decimal("13843.982"),
            ask=Decimal("13844.100"),
            spread=Decimal("0.118"),
            tick_size=Decimal("0.001"),
            timestamp=datetime.now(timezone.utc),
            source="test",
        ),
    )
    monkeypatch.setattr(
        "app.connectors.metaapi.MetaApiConnector.fetch_symbol_spec",
        lambda self, credentials, symbol, timeout=None: {"tick_size": "0.001", "tick_value": "0.001", "contract_size": "1"},
    )
    listed = client.get("/api/v1/trades", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["trades"][0]["floating_pl"] == "0.20"
    live = client.get("/api/v1/trades/live", headers=headers)
    assert live.status_code == 200, live.text
    assert live.json()["trades"][0]["floating_pl"] == "0.20"
    assert live.json()["accounts"][0]["equity"] == "196.33"
