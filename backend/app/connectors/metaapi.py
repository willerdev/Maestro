from __future__ import annotations

import re
import time
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import httpx

from app.connectors.normalize import normalize_account, normalize_position, normalize_quote
from app.connectors.types import CloseResult, ConnectionTest, ConnectorCapabilities, NormalizedAccount, NormalizedPosition, NormalizedQuote
from app.core.config import get_settings
from app.core.resilience import CircuitBreaker, CircuitOpen

_breaker = CircuitBreaker(fail_max=4, reset_seconds=45)
_PROVISIONING = "https://mt-provisioning-api-v1.agiliumtrade.agiliumtrade.ai"
_REGION = re.compile(r"[a-z0-9-]{2,40}")
_ACCOUNT_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
_TIMEFRAMES = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1mn"}
_DONE = {10008, 10009, 10010}
_CLIENT_TIMEOUT = 20.0
_CLIENT_REFRESH_TIMEOUT = 70.0
_PROVISION_TIMEOUT = 70.0
_CREATE_ATTEMPTS = 8
_CONNECT_WAIT_SECONDS = 75.0
_CONNECT_POLL_SECONDS = 3.0
_INFO_WAIT_SECONDS = 45.0
_INFO_POLL_SECONDS = 3.0


class MetaApiConnector:
    name = "metaapi"

    def capabilities(self) -> ConnectorCapabilities:
        return ConnectorCapabilities(True, True, True, "metaapi")

    def _base(self, region: str | None) -> str:
        chosen = region or get_settings().metaapi_region
        return f"https://mt-client-api-v1.{chosen}.agiliumtrade.ai"

    def _market_base(self, region: str | None) -> str:
        chosen = region or get_settings().metaapi_region
        return f"https://mt-market-data-client-api-v1.{chosen}.agiliumtrade.ai"

    def _headers(self, token: str, transaction_id: str = "") -> dict[str, str]:
        headers = {"auth-token": token, "Accept": "application/json"}
        if transaction_id:
            headers["transaction-id"] = transaction_id
        return headers

    def _timeout_for(self, url: str, timeout: float | None) -> float:
        if timeout is not None:
            return timeout
        if url.startswith(_PROVISIONING):
            return _PROVISION_TIMEOUT
        return _CLIENT_TIMEOUT

    def _request(
        self,
        method: str,
        url: str,
        token: str,
        client: httpx.Client | None = None,
        json: dict | None = None,
        timeout: float | None = None,
        transaction_id: str = "",
        raise_server_error: bool = True,
        params: dict | None = None,
    ) -> httpx.Response:
        def send() -> httpx.Response:
            kwargs: dict = {"headers": self._headers(token, transaction_id)}
            if json is not None:
                kwargs["json"] = json
            if params:
                kwargs["params"] = params
            if client is None:
                with httpx.Client(timeout=self._timeout_for(url, timeout)) as owned:
                    response = owned.request(method, url, **kwargs)
            else:
                response = client.request(method, url, **kwargs)
            if raise_server_error and response.status_code >= 500:
                raise httpx.HTTPError(f"metaapi {response.status_code}")
            return response

        if client is not None:
            return send()
        return _breaker.call(send)

    def inspect(self, credentials: dict, client: httpx.Client | None = None) -> dict:
        token = str(credentials.get("token") or "").strip()
        account_id = str(credentials.get("metaapi_account_id") or "").strip()
        login = str(credentials.get("login") or "").strip()
        password = str(credentials.get("password") or "")
        server = str(credentials.get("server") or "").strip()
        broker = str(credentials.get("broker") or "").strip()
        platform = str(credentials.get("platform") or "mt5").strip().lower()
        if platform not in {"mt4", "mt5"}:
            platform = "mt5"
        if not token:
            return _probe_fail("missing_credentials", "credentials_missing", "The MetaAPI token is not available")
        if not account_id:
            if not login or not password or not server:
                return _probe_fail("missing_credentials", "credentials_missing", "Enter the broker, server, login id, and password")
            ensured = self._ensure_trading_account(token, login, password, server, broker, platform, client)
            if not ensured["ok"]:
                return ensured
            account_id = str(ensured.get("metaapi_account_id") or "")
        if not _ACCOUNT_ID.fullmatch(account_id):
            return _probe_fail("rejected", "metaapi_account_id", "MetaAPI did not return a trading account")
        return self._inspect_account(token, account_id, credentials, client)

    def recover(self, credentials: dict, client: httpx.Client | None = None) -> dict:
        """Find an MT5 login MetaAPI already holds, apply the password, and read the live account."""
        token = str(credentials.get("token") or "").strip()
        login = str(credentials.get("login") or "").strip()
        password = str(credentials.get("password") or "")
        if not token:
            return _probe_fail("missing_credentials", "credentials_missing", "The MetaAPI token is not available")
        if not login or not password:
            return _probe_fail("missing_credentials", "credentials_missing", "Enter the MT5 account ID and password")
        try:
            listed = self._request("GET", f"{_PROVISIONING}/users/current/accounts", token, client)
        except CircuitOpen:
            return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
        except httpx.HTTPError:
            return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
        if listed.status_code == 401:
            return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
        if listed.status_code != 200:
            return _probe_fail("rejected", f"http_{listed.status_code}", _response_detail(listed, "MetaAPI account list failed"))
        match = _find_login(_account_rows(listed), login)
        if match is None:
            return _probe_fail("rejected", "metaapi_account_not_found", "MetaAPI does not have that MT5 account")
        account_id = _row_id(match)
        if not account_id:
            return _probe_fail("rejected", "metaapi_account_id", "MetaAPI did not return a trading account")
        try:
            updated = self._request(
                "PUT",
                f"{_PROVISIONING}/users/current/accounts/{account_id}",
                token,
                client,
                json={
                    "password": password,
                    "name": str(match.get("name") or login)[:64],
                    "server": str(match.get("server") or ""),
                },
                transaction_id=_transaction_id(),
                raise_server_error=False,
            )
        except CircuitOpen:
            return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
        except httpx.HTTPError:
            return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
        if updated.status_code == 401:
            return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
        if updated.status_code not in {200, 204}:
            return _probe_fail("rejected", f"http_{updated.status_code}", _response_detail(updated, "MetaAPI rejected that MT5 password"))
        redeployed = self._redeploy_trading_account(token, account_id, client)
        if not redeployed["ok"]:
            return redeployed
        waited = self._wait_until_connected(token, account_id, client)
        if not waited["ok"]:
            return waited
        recovered = {
            **credentials,
            "metaapi_account_id": account_id,
            "login": login,
            "password": password,
            "server": str(match.get("server") or credentials.get("server") or ""),
            "broker": str(credentials.get("broker") or match.get("name") or ""),
        }
        return self._inspect_account(token, account_id, recovered, client)

    def provision(self, credentials: dict, client: httpx.Client | None = None) -> dict:
        """Create or attach the MetaAPI trading account and start the terminal."""
        token = str(credentials.get("token") or "").strip()
        login = str(credentials.get("login") or "").strip()
        password = str(credentials.get("password") or "")
        server = str(credentials.get("server") or "").strip()
        broker = str(credentials.get("broker") or "").strip()
        platform = str(credentials.get("platform") or "mt5").strip().lower()
        if platform not in {"mt4", "mt5"}:
            platform = "mt5"
        if not token:
            return _probe_fail("missing_credentials", "credentials_missing", "The MetaAPI token is not available")
        if not login or not password or not server:
            return _probe_fail("missing_credentials", "credentials_missing", "Enter the broker, server, login id, and password")
        try:
            listed = self._request("GET", f"{_PROVISIONING}/users/current/accounts", token, client)
        except CircuitOpen:
            return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
        except httpx.HTTPError:
            return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
        if listed.status_code == 401:
            return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
        if listed.status_code != 200:
            return _probe_fail("rejected", f"http_{listed.status_code}", _response_detail(listed, "MetaAPI account list failed"))
        match = _find_terminal(_account_rows(listed), login, server)
        if match is None:
            created = self._create_trading_account(token, login, password, server, broker, platform, client)
            if not created["ok"]:
                return created
            account_id = str(created.get("metaapi_account_id") or "")
        else:
            account_id = _row_id(match)
            if not account_id:
                return _probe_fail("rejected", "metaapi_account_id", "MetaAPI did not return a trading account")
            connection = str(match.get("connectionStatus") or "").strip().upper()
            state = str(match.get("state") or "")
            if connection != "CONNECTED":
                try:
                    updated = self._request(
                        "PUT",
                        f"{_PROVISIONING}/users/current/accounts/{account_id}",
                        token,
                        client,
                        json={
                            "password": password,
                            "name": str(match.get("name") or login)[:64],
                            "server": str(match.get("server") or server),
                        },
                        transaction_id=_transaction_id(),
                        raise_server_error=False,
                    )
                except CircuitOpen:
                    return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
                except httpx.HTTPError:
                    return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
                if updated.status_code == 401:
                    return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
                if updated.status_code not in {200, 204}:
                    return _probe_fail("rejected", f"http_{updated.status_code}", _response_detail(updated, "MetaAPI rejected that MT5 password"))
                if state == "DEPLOYED":
                    redeployed = self._redeploy_trading_account(token, account_id, client)
                    if not redeployed["ok"]:
                        return redeployed
                else:
                    self._deploy_trading_account(token, account_id, client)
            elif state != "DEPLOYED":
                self._deploy_trading_account(token, account_id, client)
        if not _ACCOUNT_ID.fullmatch(account_id):
            return _probe_fail("rejected", "metaapi_account_id", "MetaAPI did not return a trading account")
        snapshot = self.connection_snapshot({**credentials, "metaapi_account_id": account_id}, client, read_info=False)
        if snapshot.get("error_code") in {"metaapi_unauthorized", "metaapi_account_not_found", "metaapi_unreachable", "metaapi_circuit_open"}:
            return snapshot
        return {
            "ok": True,
            "status": str(snapshot.get("connection_status") or "deploying").lower() or "deploying",
            "error_code": "",
            "detail": "",
            "region": str(snapshot.get("region") or ""),
            "metaapi_account_id": account_id,
            "state": str(snapshot.get("state") or ""),
            "connection_status": str(snapshot.get("connection_status") or ""),
            "account": None,
        }

    def connection_snapshot(self, credentials: dict, client: httpx.Client | None = None, read_info: bool = True) -> dict:
        """Read MetaAPI deploy state, broker connection, and account information when connected."""
        token = str(credentials.get("token") or "").strip()
        account_id = str(credentials.get("metaapi_account_id") or "").strip()
        if not token:
            return _probe_fail("missing_credentials", "credentials_missing", "The MetaAPI token is not available")
        if not _ACCOUNT_ID.fullmatch(account_id):
            return _probe_fail("rejected", "metaapi_account_id", "Create the MetaAPI account first")
        try:
            provision = self._request("GET", f"{_PROVISIONING}/users/current/accounts/{account_id}", token, client)
        except CircuitOpen:
            return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
        except httpx.HTTPError:
            return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
        if provision.status_code == 401:
            return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
        if provision.status_code == 404:
            return _probe_fail("rejected", "metaapi_account_not_found", "MetaAPI did not find that account id")
        if provision.status_code != 200:
            return _probe_fail("rejected", f"http_{provision.status_code}", "MetaAPI account lookup failed")
        body = provision.json()
        region = str(body.get("region") or "").strip().lower()
        state = str(body.get("state") or "")
        connection = str(body.get("connectionStatus") or "").strip().upper()
        base = {
            "ok": False,
            "status": "connecting",
            "error_code": "",
            "detail": "",
            "region": region if _REGION.fullmatch(region) else "",
            "metaapi_account_id": account_id,
            "state": state,
            "connection_status": connection,
            "account": None,
        }
        if state != "DEPLOYED" or connection != "CONNECTED":
            if state and state != "DEPLOYED":
                base["detail"] = f"MetaAPI account state is {state}"
            else:
                base["detail"] = _disconnected_detail(connection)
                base["status"] = "disconnected"
            return base
        if not read_info:
            base["ok"] = True
            base["status"] = "connected"
            return base
        inspected = self._inspect_account(token, account_id, credentials, client)
        inspected["state"] = state
        inspected["connection_status"] = connection
        return inspected

    def _inspect_account(self, token: str, account_id: str, credentials: dict, client: httpx.Client | None) -> dict:
        login = str(credentials.get("login") or "").strip()
        broker = str(credentials.get("broker") or "").strip()
        try:
            provision = self._request("GET", f"{_PROVISIONING}/users/current/accounts/{account_id}", token, client)
        except CircuitOpen:
            return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
        except httpx.HTTPError:
            return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
        if provision.status_code == 401:
            return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
        if provision.status_code == 404:
            return _probe_fail("rejected", "metaapi_account_not_found", "MetaAPI did not find that account id")
        if provision.status_code != 200:
            return _probe_fail("rejected", f"http_{provision.status_code}", "MetaAPI account lookup failed")
        body = provision.json()
        region = str(body.get("region") or "").strip().lower()
        if not _REGION.fullmatch(region):
            return _probe_fail("rejected", "metaapi_region_missing", "MetaAPI did not return a region for this account")
        state = str(body.get("state") or "")
        connection = str(body.get("connectionStatus") or "").strip().upper()
        if state != "DEPLOYED":
            return _probe_fail("not_ready", "metaapi_not_deployed", f"MetaAPI account state is {state or 'unknown'}")
        if connection != "CONNECTED":
            return _probe_fail("disconnected", "metaapi_not_connected", _disconnected_detail(connection))
        data = self._read_account_information(token, account_id, region, client)
        login = str(data.get("login") or body.get("login") or credentials.get("login") or "").strip()
        name = str(data.get("name") or body.get("name") or broker or login).strip()
        server = str(data.get("server") or body.get("server") or credentials.get("server") or "").strip()
        broker = str(credentials.get("broker") or data.get("broker") or data.get("company") or body.get("name") or "").strip()
        currency = str(data.get("currency") or body.get("baseCurrency") or "USD").strip() or "USD"
        leverage = data.get("leverage") or "100"
        return {
            "ok": True,
            "status": "connected",
            "error_code": "",
            "detail": "",
            "region": region,
            "metaapi_account_id": account_id,
            "account": {
                "display_name": name or login or "MetaAPI account",
                "account_number": login,
                "broker": broker,
                "server": server,
                "currency": currency.upper(),
                "leverage": str(leverage),
                "balance": str(data.get("balance") or "0"),
                "equity": str(data.get("equity") or "0"),
                "margin": str(data.get("margin") or "0"),
                "free_margin": str(data.get("freeMargin") or data.get("free_margin") or "0"),
                "margin_level": None if data.get("marginLevel") in (None, "") else str(data.get("marginLevel")),
            },
        }

    def test_connection(self, credentials: dict) -> ConnectionTest:
        result = self.inspect(credentials)
        return ConnectionTest(result["ok"], result["status"], result["error_code"], result["detail"])

    def fetch_account(self, credentials: dict, refresh: bool = False) -> NormalizedAccount:
        token = str(credentials["token"])
        account_id = str(credentials["metaapi_account_id"])
        url = f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}/account-information"
        response = self._request(
            "GET",
            url,
            token,
            timeout=_CLIENT_REFRESH_TIMEOUT if refresh else None,
            params={"refreshTerminalState": "true"} if refresh else None,
        )
        _raise_metaapi(response, "MetaAPI did not return account information")
        return normalize_account(response.json())

    def fetch_orders(self, credentials: dict) -> list[dict]:
        token = str(credentials.get("token") or "")
        account_id = str(credentials.get("metaapi_account_id") or "")
        if not token or not account_id:
            raise ValueError("orders_unavailable")
        url = f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}/orders"
        response = self._request("GET", url, token)
        response.raise_for_status()
        body = response.json()
        rows = body if isinstance(body, list) else body.get("orders", [])
        return [row for row in rows if isinstance(row, dict)]

    def fetch_positions(self, credentials: dict, refresh: bool = False) -> list[NormalizedPosition]:
        token = str(credentials["token"])
        account_id = str(credentials["metaapi_account_id"])
        url = f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}/positions"
        response = self._request(
            "GET",
            url,
            token,
            timeout=_CLIENT_REFRESH_TIMEOUT if refresh else None,
            params={"refreshTerminalState": "true"} if refresh else None,
        )
        _raise_metaapi(response, "MetaAPI did not return open trades")
        body = response.json()
        rows = body if isinstance(body, list) else body.get("positions", [])
        return [normalize_position(row, account_id) for row in rows]

    def fetch_deals(self, credentials: dict, start, end) -> list[dict]:
        from urllib.parse import quote

        token = str(credentials["token"])
        account_id = str(credentials["metaapi_account_id"])
        start_text = quote(start.strftime("%Y-%m-%dT%H:%M:%S.000Z"), safe="")
        end_text = quote(end.strftime("%Y-%m-%dT%H:%M:%S.000Z"), safe="")
        url = f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}/history-deals/time/{start_text}/{end_text}"
        rows: list[dict] = []
        offset = 0
        while True:
            response = self._request("GET", url, token, params={"offset": offset, "limit": 1000})
            _raise_metaapi(response, "MetaAPI did not return closed trades")
            body = response.json()
            page = body if isinstance(body, list) else list(body.get("deals") or [])
            rows.extend(row for row in page if isinstance(row, dict))
            if len(page) < 1000:
                return rows
            offset += 1000
            if offset >= 10000:
                return rows

    def fetch_quote(self, credentials: dict, symbol: str, timeout: float | None = None) -> NormalizedQuote:
        token = str(credentials["token"])
        account_id = str(credentials["metaapi_account_id"])
        url = f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}/symbols/{quote(symbol, safe='')}/current-price"
        response = self._request("GET", url, token, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
        payload["symbol"] = symbol
        return normalize_quote(payload, source="metaapi")

    def close_all(self, credentials: dict) -> CloseResult:
        token = str(credentials.get("token") or "")
        account_id = str(credentials.get("metaapi_account_id") or "")
        if not token or not account_id:
            return CloseResult(False, "metaapi", error_code="credentials_missing")
        try:
            positions = self.fetch_positions(credentials)
        except Exception:  # noqa: BLE001
            return CloseResult(False, "metaapi", error_code="positions_unavailable")
        closed: list[str] = []
        for position in positions:
            url = (
                f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}"
                f"/positions/{position.ticket}"
            )
            try:
                response = self._request("DELETE", url, token)
            except Exception:  # noqa: BLE001
                return CloseResult(False, "metaapi", closed_tickets=closed, error_code="close_failed")
            if response.status_code in {200, 204}:
                closed.append(position.ticket)
        return CloseResult(True, "metaapi", closed_tickets=closed)

    def trade(self, credentials: dict, body: dict) -> dict:
        token = str(credentials.get("token") or "")
        account_id = str(credentials.get("metaapi_account_id") or "")
        if not token or not account_id:
            return _trade_fail("credentials_missing")
        url = f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}/trade"
        try:
            response = self._request("POST", url, token, json=body)
        except CircuitOpen:
            return _trade_fail("metaapi_circuit_open")
        except httpx.HTTPError:
            return _trade_fail("metaapi_unreachable")
        return _trade_result(response)

    def fetch_candles(self, credentials: dict, symbol: str, timeframe: str, limit: int = 200) -> list[dict]:
        token = str(credentials.get("token") or "")
        account_id = str(credentials.get("metaapi_account_id") or "")
        if timeframe not in _TIMEFRAMES:
            raise ValueError("unsupported timeframe")
        if not token or not account_id or not symbol.strip():
            raise ValueError("candles_unavailable")
        safe_symbol = quote(symbol.strip(), safe="")
        url = (
            f"{self._market_base(credentials.get('region'))}/users/current/accounts/{account_id}"
            f"/historical-market-data/symbols/{safe_symbol}/timeframes/{timeframe}/candles?limit={limit}"
        )
        response = self._request("GET", url, token)
        response.raise_for_status()
        body = response.json()
        rows = body if isinstance(body, list) else body.get("candles", [])
        candles = []
        seen: set[int] = set()
        for row in rows:
            candle = _candle(row)
            if candle is None or candle["time"] in seen:
                continue
            seen.add(candle["time"])
            candles.append(candle)
        candles.sort(key=lambda item: item["time"])
        return candles

    def fetch_symbol_spec(self, credentials: dict, symbol: str, timeout: float | None = None) -> dict:
        token = str(credentials.get("token") or "")
        account_id = str(credentials.get("metaapi_account_id") or "")
        safe_symbol = quote(symbol.strip(), safe="")
        url = f"{self._base(credentials.get('region'))}/users/current/accounts/{account_id}/symbols/{safe_symbol}/specification"
        response = self._request("GET", url, token, timeout=timeout)
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError("symbol spec unavailable")
        return _spec_payload(body)

    def _ensure_trading_account(
        self,
        token: str,
        login: str,
        password: str,
        server: str,
        broker: str,
        platform: str,
        client: httpx.Client | None,
    ) -> dict:
        try:
            listed = self._request("GET", f"{_PROVISIONING}/users/current/accounts", token, client)
        except CircuitOpen:
            return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
        except httpx.HTTPError:
            return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
        if listed.status_code == 401:
            return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
        if listed.status_code != 200:
            return _probe_fail("rejected", f"http_{listed.status_code}", _response_detail(listed, "MetaAPI account list failed"))
        match = _find_terminal(_account_rows(listed), login, server)
        if match is None:
            created = self._create_trading_account(token, login, password, server, broker, platform, client)
            if not created["ok"]:
                return created
            account_id = str(created.get("metaapi_account_id") or "")
        else:
            account_id = _row_id(match)
            if not account_id:
                return _probe_fail("rejected", "metaapi_account_id", "MetaAPI did not return a trading account")
            connection = str(match.get("connectionStatus") or "").strip().upper()
            state = str(match.get("state") or "")
            if password and connection != "CONNECTED":
                try:
                    updated = self._request(
                        "PUT",
                        f"{_PROVISIONING}/users/current/accounts/{account_id}",
                        token,
                        client,
                        json={
                            "password": password,
                            "name": str(match.get("name") or login)[:64],
                            "server": str(match.get("server") or server),
                        },
                        transaction_id=_transaction_id(),
                        raise_server_error=False,
                    )
                except CircuitOpen:
                    return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
                except httpx.HTTPError:
                    return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
                if updated.status_code == 401:
                    return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
                if updated.status_code not in {200, 204}:
                    return _probe_fail("rejected", f"http_{updated.status_code}", _response_detail(updated, "MetaAPI rejected that MT5 password"))
                if state == "DEPLOYED":
                    redeployed = self._redeploy_trading_account(token, account_id, client)
                    if not redeployed["ok"]:
                        return redeployed
                else:
                    self._deploy_trading_account(token, account_id, client)
            elif state != "DEPLOYED":
                self._deploy_trading_account(token, account_id, client)
        if not _ACCOUNT_ID.fullmatch(account_id):
            return _probe_fail("rejected", "metaapi_account_id", "MetaAPI did not return a trading account")
        waited = self._wait_until_connected(token, account_id, client)
        if not waited["ok"]:
            return waited
        return {"ok": True, "status": "connected", "error_code": "", "detail": "", "region": "", "metaapi_account_id": account_id, "account": None}

    def _create_trading_account(
        self,
        token: str,
        login: str,
        password: str,
        server: str,
        broker: str,
        platform: str,
        client: httpx.Client | None,
    ) -> dict:
        payload = {
            "type": "cloud-g2",
            "login": login,
            "password": password,
            "name": (f"{broker} {login}" if broker else login)[:64],
            "server": server,
            "platform": platform,
            "magic": 0,
            "quoteStreamingIntervalInSeconds": 2.5,
            "reliability": "high",
            "region": get_settings().metaapi_region,
            "manualTrades": True,
        }
        if broker:
            payload["keywords"] = [broker]
        transaction_id = _transaction_id()
        created: httpx.Response | None = None
        for _attempt in range(_CREATE_ATTEMPTS):
            try:
                created = self._request(
                    "POST",
                    f"{_PROVISIONING}/users/current/accounts",
                    token,
                    client,
                    json=payload,
                    timeout=_PROVISION_TIMEOUT,
                    transaction_id=transaction_id,
                    raise_server_error=False,
                )
            except CircuitOpen:
                return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
            except httpx.HTTPError as exc:
                recovered = self._recover_created_account(token, login, server, client)
                if recovered:
                    self._deploy_trading_account(token, recovered, client)
                    return {"ok": True, "status": "connected", "error_code": "", "detail": "", "region": "", "metaapi_account_id": recovered, "account": None}
                if isinstance(exc, httpx.TimeoutException):
                    return _probe_fail("unreachable", "metaapi_timeout", "MetaAPI timed out while creating the trading account")
                return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI could not create the trading account")
            if created.status_code == 401:
                return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
            if created.status_code == 202:
                time.sleep(_retry_delay(created))
                continue
            if created.status_code >= 500:
                recovered = self._recover_created_account(token, login, server, client)
                if recovered:
                    self._deploy_trading_account(token, recovered, client)
                    return {"ok": True, "status": "connected", "error_code": "", "detail": "", "region": "", "metaapi_account_id": recovered, "account": None}
                return _probe_fail("rejected", f"http_{created.status_code}", _response_detail(created, "MetaAPI could not create the trading account"))
            if created.status_code not in {200, 201}:
                return _probe_fail("rejected", f"http_{created.status_code}", _response_detail(created, "MetaAPI could not add that broker login"))
            account_id = _created_id(created)
            if not account_id:
                recovered = self._recover_created_account(token, login, server, client)
                if not recovered:
                    return _probe_fail("rejected", "metaapi_account_id", "MetaAPI did not return a trading account")
                account_id = recovered
            self._deploy_trading_account(token, account_id, client)
            return {"ok": True, "status": "connected", "error_code": "", "detail": "", "region": "", "metaapi_account_id": account_id, "account": None}
        recovered = self._recover_created_account(token, login, server, client)
        if recovered:
            self._deploy_trading_account(token, recovered, client)
            return {"ok": True, "status": "connected", "error_code": "", "detail": "", "region": "", "metaapi_account_id": recovered, "account": None}
        detail = _response_detail(created, "MetaAPI is still creating the trading account") if created is not None else "MetaAPI is still creating the trading account"
        return _probe_fail("not_ready", "metaapi_create_pending", detail)

    def _recover_created_account(self, token: str, login: str, server: str, client: httpx.Client | None) -> str:
        try:
            listed = self._request("GET", f"{_PROVISIONING}/users/current/accounts", token, client)
        except (CircuitOpen, httpx.HTTPError):
            return ""
        if listed.status_code != 200:
            return ""
        match = _find_terminal(_account_rows(listed), login, server)
        return _row_id(match) if match else ""

    def _deploy_trading_account(self, token: str, account_id: str, client: httpx.Client | None) -> None:
        try:
            self._request(
                "POST",
                f"{_PROVISIONING}/users/current/accounts/{account_id}/deploy",
                token,
                client,
                transaction_id=_transaction_id(),
            )
        except (CircuitOpen, httpx.HTTPError):
            pass

    def _redeploy_trading_account(self, token: str, account_id: str, client: httpx.Client | None) -> dict:
        """Restart a deployed terminal so an updated MT5 password is applied."""
        try:
            response = self._request(
                "POST",
                f"{_PROVISIONING}/users/current/accounts/{account_id}/redeploy",
                token,
                client,
                transaction_id=_transaction_id(),
                raise_server_error=False,
            )
        except CircuitOpen:
            return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
        except httpx.HTTPError:
            return _probe_fail("unreachable", "metaapi_unreachable", "MetaAPI request failed")
        if response.status_code == 401:
            return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
        if response.status_code == 404:
            return _probe_fail("rejected", "metaapi_account_not_found", "MetaAPI did not find that account id")
        if response.status_code not in {200, 204}:
            return _probe_fail("rejected", f"http_{response.status_code}", _response_detail(response, "MetaAPI could not redeploy that trading account"))
        return {"ok": True, "status": "deploying", "error_code": "", "detail": "", "region": "", "metaapi_account_id": account_id, "account": None}

    def _wait_until_connected(self, token: str, account_id: str, client: httpx.Client | None) -> dict:
        deadline = time.monotonic() + _CONNECT_WAIT_SECONDS
        last_state = ""
        last_connection = ""
        while True:
            try:
                provision = self._request("GET", f"{_PROVISIONING}/users/current/accounts/{account_id}", token, client)
            except CircuitOpen:
                return _probe_fail("circuit_open", "metaapi_circuit_open", "MetaAPI circuit is open")
            except httpx.HTTPError:
                provision = None
            if provision is not None:
                if provision.status_code == 401:
                    return _probe_fail("rejected", "metaapi_unauthorized", "MetaAPI rejected the token")
                if provision.status_code == 404:
                    return _probe_fail("rejected", "metaapi_account_not_found", "MetaAPI did not find that account id")
                if provision.status_code == 200:
                    body = provision.json()
                    last_state = str(body.get("state") or "")
                    last_connection = str(body.get("connectionStatus") or "").strip().upper()
                    if last_state == "DEPLOYED" and last_connection == "CONNECTED":
                        return {"ok": True, "status": "connected", "error_code": "", "detail": "", "region": "", "metaapi_account_id": account_id, "account": None}
                    if last_state != "DEPLOYED":
                        self._deploy_trading_account(token, account_id, client)
            if time.monotonic() >= deadline:
                break
            time.sleep(_CONNECT_POLL_SECONDS)
        if last_state and last_state != "DEPLOYED":
            return _probe_fail("not_ready", "metaapi_not_deployed", f"MetaAPI account state is {last_state}")
        return _probe_fail("disconnected", "metaapi_not_connected", _disconnected_detail(last_connection))

    def _read_account_information(self, token: str, account_id: str, region: str, client: httpx.Client | None) -> dict:
        info_url = f"{self._base(region)}/users/current/accounts/{account_id}/account-information"
        deadline = time.monotonic() + _INFO_WAIT_SECONDS
        while True:
            try:
                info = self._request("GET", info_url, token, client, timeout=_CLIENT_TIMEOUT, raise_server_error=False)
            except (CircuitOpen, httpx.HTTPError):
                info = None
            if info is not None and info.status_code == 200:
                try:
                    payload = info.json()
                except ValueError:
                    payload = None
                if isinstance(payload, dict):
                    return payload
            if time.monotonic() >= deadline:
                return {}
            time.sleep(_INFO_POLL_SECONDS)


def _disconnected_detail(connection: str) -> str:
    status = connection.strip().upper()
    if status and status != "CONNECTED":
        return f"MetaAPI is not connected to the broker ({status})"
    return "MetaAPI is not connected to the broker"


def _probe_fail(status: str, error_code: str, detail: str) -> dict:
    return {"ok": False, "status": status, "error_code": error_code, "detail": detail, "region": "", "metaapi_account_id": "", "account": None}


def _account_rows(response: httpx.Response) -> list[dict]:
    try:
        body = response.json()
    except ValueError:
        return []
    if isinstance(body, list):
        rows = body
    elif isinstance(body, dict):
        rows = body.get("items") or body.get("accounts") or []
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def _find_terminal(rows: list[dict], login: str, server: str) -> dict | None:
    wanted_login = login.strip()
    wanted_server = server.strip().lower()
    for row in rows:
        if str(row.get("login") or "").strip() == wanted_login and str(row.get("server") or "").strip().lower() == wanted_server:
            return row
    return None


def _find_login(rows: list[dict], login: str) -> dict | None:
    wanted = login.strip()
    matches = [row for row in rows if str(row.get("login") or "").strip() == wanted]
    if not matches:
        return None
    for row in matches:
        if str(row.get("connectionStatus") or "").strip().upper() == "CONNECTED":
            return row
    return matches[0]


def _row_id(row: dict) -> str:
    for key in ("_id", "id", "accountId"):
        value = str(row.get(key) or "").strip()
        if _ACCOUNT_ID.fullmatch(value):
            return value
    return ""


def _transaction_id() -> str:
    return uuid.uuid4().hex


def _retry_delay(response: httpx.Response) -> float:
    raw = str(response.headers.get("retry-after") or "").strip()
    if raw.isdigit():
        return max(0.0, min(float(raw), 15.0))
    return 2.0


def _created_id(response: httpx.Response) -> str:
    try:
        parsed = response.json()
    except ValueError:
        parsed = None
    if isinstance(parsed, str) and _ACCOUNT_ID.fullmatch(parsed.strip()):
        return parsed.strip()
    if isinstance(parsed, dict):
        found = _row_id(parsed)
        if found:
            return found
    location = str(response.headers.get("location") or "")
    account_id = location.rstrip("/").split("/")[-1]
    return account_id if _ACCOUNT_ID.fullmatch(account_id) else ""


def _raise_metaapi(response: httpx.Response, fallback: str) -> None:
    if response.status_code < 400:
        return
    detail = _response_detail(response, fallback)
    lowered = detail.lower()
    if response.status_code in {401, 403} or any(word in lowered for word in ("billing", "payment", "unpaid", "subscription", "quota", "not paid", "top up", "top-up")):
        raise RuntimeError(f"MetaAPI billing or access problem: {detail}")
    if response.status_code == 404:
        raise RuntimeError("MetaAPI cannot find this trading account")
    raise RuntimeError(detail)


def _response_detail(response: httpx.Response, fallback: str) -> str:
    try:
        body = response.json()
    except ValueError:
        return fallback
    if isinstance(body, dict):
        text = str(body.get("message") or body.get("error") or "").strip()
        if text:
            return text[:240]
    return fallback


def _trade_fail(message: str) -> dict:
    return {"ok": False, "numeric_code": 0, "string_code": "", "message": message, "order_id": "", "position_id": ""}


def _trade_result(response: httpx.Response) -> dict:
    data: dict = {}
    try:
        parsed = response.json()
        if isinstance(parsed, dict):
            data = parsed
    except ValueError:
        data = {}
    raw_code = data.get("numericCode")
    try:
        numeric = int(raw_code) if raw_code is not None else response.status_code
    except (TypeError, ValueError):
        numeric = response.status_code
    message = str(data.get("message") or data.get("stringCode") or "")[:240]
    confirmed = response.status_code < 300 and numeric in _DONE
    if response.status_code < 300 and raw_code is None:
        confirmed = False
        message = message or "MetaAPI did not confirm the order"
    if not message and not confirmed:
        message = "MetaAPI rejected the order"
    return {
        "ok": confirmed,
        "numeric_code": numeric,
        "string_code": str(data.get("stringCode") or "")[:80],
        "message": message,
        "order_id": str(data.get("orderId") or ""),
        "position_id": str(data.get("positionId") or ""),
    }


def _candle(row: object) -> dict | None:
    if not isinstance(row, dict) or "time" not in row:
        return None
    text = str(row["time"]).replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
        prices = [Decimal(str(row[name])) for name in ("open", "high", "low", "close")]
    except (InvalidOperation, KeyError, ValueError):
        return None
    candle = {
        "time": int(moment.timestamp()),
        "open": str(prices[0]),
        "high": str(prices[1]),
        "low": str(prices[2]),
        "close": str(prices[3]),
    }
    volume = row.get("tickVolume", row.get("volume"))
    if volume not in (None, ""):
        try:
            candle["volume"] = str(Decimal(str(volume)))
        except (InvalidOperation, ValueError):
            pass
    return candle


def _dec(value: object, default: str) -> str:
    if value in (None, ""):
        return default
    try:
        return str(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return default


def _spec_payload(body: dict) -> dict:
    tick = _dec(body.get("tickSize") or body.get("point"), "0")
    contract = _dec(body.get("contractSize") or body.get("tradeContractSize"), "0")
    tick_value = body.get("tickValue")
    if tick_value in (None, ""):
        try:
            tick_value = str(Decimal(tick) * Decimal(contract))
        except InvalidOperation:
            tick_value = "0"
    return {
        "tick_size": tick,
        "tick_value": _dec(tick_value, "0"),
        "contract_size": contract,
        "volume_min": _dec(body.get("minVolume"), "0.01"),
        "volume_max": _dec(body.get("maxVolume"), "100"),
        "volume_step": _dec(body.get("volumeStep"), "0.01"),
        "profit_currency": str(body.get("profitCurrency") or "USD"),
        "digits": int(body.get("digits") or 5),
        "calc_mode": "forex",
        "asset_class": "forex",
    }
