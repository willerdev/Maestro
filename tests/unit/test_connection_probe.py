import json

import httpx

from app.connectors.metaapi import MetaApiConnector, _raise_metaapi
from app.services.live_trades import _safe_detail

_ACCOUNT = "1eda642a-a9a3-457c-99af-3bc5e8d5c4c9"


def _provision(**overrides):
    body = {
        "_id": _ACCOUNT,
        "login": "50194988",
        "name": "mt5a",
        "server": "ICMarketsSC-Demo",
        "state": "DEPLOYED",
        "connectionStatus": "CONNECTED",
        "region": "london",
        "baseCurrency": "USD",
    }
    body.update(overrides)
    return body


def test_metaapi_region_and_identity_come_from_the_token_lookup():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["auth-token"] == "secret-token"
        if "provisioning" in str(request.url):
            return httpx.Response(200, json=_provision())
        assert "mt-client-api-v1.london.agiliumtrade.ai" in str(request.url)
        return httpx.Response(
            200,
            json={
                "login": 50194988,
                "name": "mt5a",
                "server": "ICMarketsSC-Demo",
                "broker": "Raw Trading Ltd",
                "currency": "USD",
                "leverage": 500,
                "balance": 1000,
                "equity": 990,
                "margin": 0,
                "freeMargin": 990,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect(
            {"token": "secret-token", "metaapi_account_id": _ACCOUNT},
            client,
        )
    assert result["ok"] is True
    assert result["region"] == "london"
    assert result["account"]["account_number"] == "50194988"
    assert result["account"]["broker"] == "Raw Trading Ltd"
    assert result["account"]["leverage"] == "500"
    assert "secret-token" not in str(result)


def test_nowpayments_payment_returns_a_deposit_address():
    import json
    from decimal import Decimal

    from app.connectors.payments import NowPaymentsConnector

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "POST" and url.endswith("/payment"):
            body = json.loads(request.content)
            assert body["pay_currency"] == "usdttrc20"
            assert body["price_currency"] == "usdttrc20"
            return httpx.Response(
                201,
                json={"payment_id": "pay_1", "pay_address": "TXYZDEPOSITADDRESS000000000000000", "pay_amount": "10", "pay_currency": "usdttrc20", "payment_status": "waiting"},
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = NowPaymentsConnector().create_payment(
            {"api_key": "now-key-123456", "api_url": "https://api.nowpayments.io/v1"},
            sandbox=False,
            price_amount=Decimal("10"),
            price_currency="usdttrc20",
            pay_currency="usdttrc20",
            order_id="order1",
            description="deposit",
            callback_url="https://desk.example/ipn",
            client=client,
        )
    assert result["pay_address"].startswith("T")
    assert result["provider_payment_id"] == "pay_1"


def test_metaapi_creates_cloud_account_from_broker_login():
    created = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "GET" and url.rstrip("/").endswith("/accounts"):
            return httpx.Response(200, json=[])
        if request.method == "POST" and url.rstrip("/").endswith("/accounts"):
            created.append(request)
            return httpx.Response(201, json={"id": _ACCOUNT})
        if request.method == "POST" and url.endswith("/deploy"):
            return httpx.Response(204)
        if "account-information" in url:
            return httpx.Response(
                200,
                json={
                    "login": 50194988,
                    "name": "mt5a",
                    "server": "ICMarketsSC-Demo",
                    "company": "Raw Trading Ltd",
                    "currency": "USD",
                    "leverage": 500,
                    "balance": 1000,
                    "equity": 990,
                },
            )
        return httpx.Response(200, json=_provision())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect(
            {
                "token": "secret-token",
                "broker": "IC Markets",
                "server": "ICMarketsSC-Demo",
                "login": "50194988",
                "password": "broker-password",
            },
            client,
        )
    assert result["ok"] is True
    assert result["metaapi_account_id"] == _ACCOUNT
    assert result["account"]["broker"] == "IC Markets"
    assert result["account"]["account_number"] == "50194988"
    assert b"broker-password" in created[0].content
    assert len(created[0].headers["transaction-id"]) == 32
    assert b'"reliability":"high"' in created[0].content or b'"reliability": "high"' in created[0].content
    assert "broker-password" not in str(result)
    assert "secret-token" not in str(result)


def test_metaapi_retries_create_when_broker_detection_is_pending(monkeypatch):
    monkeypatch.setattr("app.connectors.metaapi.time.sleep", lambda _seconds: None)
    creates = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "GET" and url.rstrip("/").endswith("/accounts"):
            return httpx.Response(200, json=[])
        if request.method == "POST" and url.rstrip("/").endswith("/accounts"):
            creates.append(request.headers["transaction-id"])
            if len(creates) == 1:
                return httpx.Response(
                    202,
                    json={"message": "Automatic broker settings detection is in progress, please retry in 60 seconds"},
                    headers={"Retry-After": "0"},
                )
            return httpx.Response(201, json={"id": _ACCOUNT, "state": "DEPLOYED"})
        if request.method == "POST" and url.endswith("/deploy"):
            return httpx.Response(204)
        if "account-information" in url:
            return httpx.Response(
                200,
                json={"login": 50194988, "name": "mt5a", "server": "ICMarketsSC-Demo", "broker": "Raw Trading Ltd", "currency": "USD", "leverage": 500},
            )
        return httpx.Response(200, json=_provision())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect(
            {"token": "secret-token", "broker": "IC Markets", "server": "ICMarketsSC-Demo", "login": "50194988", "password": "pw"},
            client,
        )
    assert result["ok"] is True
    assert result["metaapi_account_id"] == _ACCOUNT
    assert len(creates) == 2
    assert creates[0] == creates[1]
    assert len(creates[0]) == 32


def test_metaapi_create_timeout_recovers_account_from_the_list(monkeypatch):
    monkeypatch.setattr("app.connectors.metaapi.time.sleep", lambda _seconds: None)
    listed = {"ready": False}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "GET" and url.rstrip("/").endswith("/accounts"):
            if listed["ready"]:
                return httpx.Response(200, json=[_provision()])
            return httpx.Response(200, json=[])
        if request.method == "POST" and url.rstrip("/").endswith("/accounts"):
            listed["ready"] = True
            raise httpx.TimeoutException("create timed out")
        if request.method == "POST" and url.endswith("/deploy"):
            return httpx.Response(204)
        if "account-information" in url:
            return httpx.Response(
                200,
                json={"login": 50194988, "name": "mt5a", "server": "ICMarketsSC-Demo", "broker": "Raw Trading Ltd", "currency": "USD", "leverage": 500},
            )
        return httpx.Response(200, json=_provision())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect(
            {"token": "secret-token", "broker": "IC Markets", "server": "ICMarketsSC-Demo", "login": "50194988", "password": "pw"},
            client,
        )
    assert result["ok"] is True
    assert result["metaapi_account_id"] == _ACCOUNT


def test_metaapi_reuses_existing_cloud_account():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "POST":
            return httpx.Response(500, json={"message": "should reuse"})
        if url.rstrip("/").endswith("/accounts"):
            return httpx.Response(200, json=[_provision()])
        if "account-information" in url:
            return httpx.Response(
                200,
                json={"login": 50194988, "name": "mt5a", "server": "ICMarketsSC-Demo", "broker": "Raw Trading Ltd", "currency": "USD", "leverage": 500},
            )
        return httpx.Response(200, json=_provision())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect(
            {"token": "secret-token", "broker": "IC Markets", "server": "ICMarketsSC-Demo", "login": "50194988", "password": "pw"},
            client,
        )
    assert result["ok"] is True
    assert result["metaapi_account_id"] == _ACCOUNT


def test_metaapi_retries_account_information_after_the_broker_connects(monkeypatch):
    monkeypatch.setattr("app.connectors.metaapi.time.sleep", lambda _seconds: None)
    calls = {"info": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "account-information" in url:
            calls["info"] += 1
            if calls["info"] == 1:
                return httpx.Response(504, json={"message": "not synchronized yet"})
            return httpx.Response(
                200,
                json={"login": 50194988, "name": "mt5a", "server": "ICMarketsSC-Demo", "broker": "Raw Trading Ltd", "currency": "USD", "leverage": 500, "balance": 1000, "equity": 990},
            )
        return httpx.Response(200, json=_provision())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect({"token": "secret-token", "metaapi_account_id": _ACCOUNT}, client)
    assert result["ok"] is True
    assert result["account"]["balance"] == "1000"
    assert calls["info"] == 2


def test_metaapi_connected_account_is_kept_when_information_lags(monkeypatch):
    monkeypatch.setattr("app.connectors.metaapi.time.sleep", lambda _seconds: None)
    monkeypatch.setattr("app.connectors.metaapi._INFO_WAIT_SECONDS", 0)

    def handler(request: httpx.Request) -> httpx.Response:
        if "account-information" in str(request.url):
            return httpx.Response(504, json={"message": "not synchronized yet"})
        return httpx.Response(200, json=_provision())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect(
            {"token": "secret-token", "metaapi_account_id": _ACCOUNT, "login": "50194988", "server": "ICMarketsSC-Demo", "broker": "IC Markets"},
            client,
        )
    assert result["ok"] is True
    assert result["metaapi_account_id"] == _ACCOUNT
    assert result["account"]["account_number"] == "50194988"
    assert result["account"]["server"] == "ICMarketsSC-Demo"


def test_metaapi_recovers_an_existing_login_without_creating_it(monkeypatch):
    monkeypatch.setattr("app.connectors.metaapi.time.sleep", lambda _seconds: None)
    created = []
    credentials = []
    redeployed = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "POST" and url.rstrip("/").endswith("/accounts"):
            created.append(url)
            return httpx.Response(500, json={"message": "should not create"})
        if request.method == "PUT" and f"/accounts/{_ACCOUNT}" in url and not url.endswith("/deploy"):
            credentials.append(request.content)
            return httpx.Response(204)
        if request.method == "POST" and url.endswith("/redeploy"):
            redeployed.append(url)
            return httpx.Response(204)
        if request.method == "GET" and url.rstrip("/").endswith("/accounts"):
            return httpx.Response(200, json=[_provision(login="101600796", server="DerivSVG-Server-02", name="Deriv")])
        if "account-information" in url:
            return httpx.Response(
                200,
                json={
                    "login": 101600796,
                    "name": "Deriv",
                    "server": "DerivSVG-Server-02",
                    "broker": "Deriv",
                    "currency": "USD",
                    "leverage": 100,
                    "balance": 500,
                    "equity": 500,
                },
            )
        return httpx.Response(200, json=_provision(login="101600796", server="DerivSVG-Server-02", name="Deriv"))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().recover(
            {"token": "secret-token", "login": "101600796", "password": "broker-password"},
            client,
        )
    assert result["ok"] is True
    assert result["metaapi_account_id"] == _ACCOUNT
    assert result["account"]["account_number"] == "101600796"
    assert result["account"]["server"] == "DerivSVG-Server-02"
    assert created == []
    assert redeployed
    assert b"broker-password" in credentials[0]
    assert b"DerivSVG-Server-02" in credentials[0]
    assert "broker-password" not in str(result)
    assert "secret-token" not in str(result)


def test_metaapi_recover_redeploys_a_disconnected_login(monkeypatch):
    monkeypatch.setattr("app.connectors.metaapi.time.sleep", lambda _seconds: None)
    monkeypatch.setattr("app.connectors.metaapi._CONNECT_WAIT_SECONDS", 0)
    redeployed = []
    polls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "POST" and url.rstrip("/").endswith("/accounts"):
            return httpx.Response(500, json={"message": "should not create"})
        if request.method == "PUT" and f"/accounts/{_ACCOUNT}" in url:
            return httpx.Response(204)
        if request.method == "POST" and url.endswith("/redeploy"):
            redeployed.append(url)
            return httpx.Response(204)
        if request.method == "GET" and url.rstrip("/").endswith("/accounts"):
            return httpx.Response(200, json=[_provision(login="101600796", server="DerivSVG-Server-02", name="Deriv", connectionStatus="DISCONNECTED")])
        if "account-information" in url:
            return httpx.Response(
                200,
                json={
                    "login": 101600796,
                    "name": "Deriv",
                    "server": "DerivSVG-Server-02",
                    "broker": "Deriv",
                    "currency": "USD",
                    "leverage": 100,
                    "balance": 500,
                    "equity": 500,
                },
            )
        polls["count"] += 1
        status = "CONNECTED" if redeployed else "DISCONNECTED"
        return httpx.Response(200, json=_provision(login="101600796", server="DerivSVG-Server-02", name="Deriv", connectionStatus=status))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().recover(
            {"token": "secret-token", "login": "101600796", "password": "broker-password"},
            client,
        )
    assert redeployed
    assert result["ok"] is True
    assert result["account"]["account_number"] == "101600796"


def test_metaapi_recover_reports_when_the_login_is_missing():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and str(request.url).rstrip("/").endswith("/accounts"):
            return httpx.Response(200, json=[_provision()])
        return httpx.Response(500, json={"message": "should not continue"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().recover(
            {"token": "secret-token", "login": "101600796", "password": "broker-password"},
            client,
        )
    assert result["ok"] is False
    assert result["error_code"] == "metaapi_account_not_found"
    assert result["detail"] == "MetaAPI does not have that MT5 account"


def test_metaapi_provision_creates_then_reports_connection_without_waiting(monkeypatch):
    monkeypatch.setattr("app.connectors.metaapi.time.sleep", lambda _seconds: None)
    created = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "GET" and url.rstrip("/").endswith("/accounts"):
            return httpx.Response(200, json=[])
        if request.method == "POST" and url.rstrip("/").endswith("/accounts"):
            created.append(json.loads(request.content))
            return httpx.Response(201, json={"id": _ACCOUNT})
        if request.method == "POST" and url.endswith("/deploy"):
            return httpx.Response(204)
        if request.method == "GET" and f"/accounts/{_ACCOUNT}" in url:
            return httpx.Response(200, json=_provision(state="DEPLOYING", connectionStatus="DISCONNECTED", region="london"))
        return httpx.Response(500, json={"message": "unexpected"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().provision(
            {"token": "secret-token", "login": "50194988", "password": "broker-password", "server": "ICMarketsSC-Demo", "platform": "mt4"},
            client,
        )
    assert result["ok"] is True
    assert result["metaapi_account_id"] == _ACCOUNT
    assert result["connection_status"] == "DISCONNECTED"
    assert created[0]["platform"] == "mt4"
    assert "broker-password" not in str(result)


def test_metaapi_status_reads_account_information_when_connected():
    def handler(request: httpx.Request) -> httpx.Response:
        if "account-information" in str(request.url):
            return httpx.Response(200, json={"login": 101600796, "balance": 250, "equity": 240, "currency": "USD", "leverage": 100, "server": "DerivSVG-Server-02", "broker": "Deriv"})
        return httpx.Response(200, json=_provision(login="101600796", server="DerivSVG-Server-02", name="Deriv"))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().connection_snapshot({"token": "secret-token", "metaapi_account_id": _ACCOUNT, "login": "101600796"}, client)
    assert result["ok"] is True
    assert result["connection_status"] == "CONNECTED"
    assert result["account"]["equity"] == "240"
    assert result["account"]["balance"] == "250"


def test_metaapi_unpaid_bill_is_reported_as_billing():
    response = httpx.Response(403, json={"message": "Please top up your account"})
    try:
        _raise_metaapi(response, "MetaAPI did not return account information")
        raise AssertionError("expected a billing error")
    except RuntimeError as exc:
        assert "billing or access" in str(exc)
        assert "billing or access" in _safe_detail(exc)


def test_metaapi_disconnected_account_cannot_continue():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "provisioning" in str(request.url)
        return httpx.Response(200, json=_provision(connectionStatus="DISCONNECTED"))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = MetaApiConnector().inspect({"token": "secret-token", "metaapi_account_id": _ACCOUNT}, client)
    assert result["ok"] is False
    assert result["error_code"] == "metaapi_not_connected"
    assert result["region"] == ""
