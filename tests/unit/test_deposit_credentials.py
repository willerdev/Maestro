from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import payment_service


class _FakeSettings:
    nowpayments_api_key = ""
    nowpayments_api_url = "https://api.nowpayments.io/v1"
    nowpayments_ipn_secret = ""
    nowpayments_payout_email = ""
    nowpayments_payout_password = ""
    deposit_trc20_address = "TDepositFallbackAddress1234567890123"


def test_credentials_for_falls_back_when_secrets_cannot_open(monkeypatch):
    monkeypatch.setattr(payment_service, "get_settings", lambda: _FakeSettings())
    monkeypatch.setattr(
        payment_service,
        "decrypt_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("bad key")),
    )
    row = SimpleNamespace(secret_nonce=b"n", secret_ciphertext=b"c", provider="nowpayments")
    credentials = payment_service._credentials_for(row)
    assert credentials["deposit_address"] == _FakeSettings.deposit_trc20_address
    assert credentials.get("api_key") == ""


def test_create_payment_returns_static_address_without_api_key(monkeypatch):
    monkeypatch.setattr(payment_service, "get_settings", lambda: _FakeSettings())
    monkeypatch.setattr(
        payment_service,
        "decrypt_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("bad key")),
    )
    monkeypatch.setattr(payment_service, "_callback_url", lambda _row: "https://example.test/ipn")
    org_id = uuid4()
    user = SimpleNamespace(id=uuid4(), organization_id=org_id)
    row = SimpleNamespace(
        organization_id=org_id,
        provider="nowpayments",
        sandbox=False,
        enabled=True,
        secret_nonce=b"n",
        secret_ciphertext=b"c",
    )
    monkeypatch.setattr(payment_service, "_config", lambda _db, _org: row)

    added = []

    class _DB:
        def add(self, item):
            added.append(item)

        def flush(self):
            return None

    monkeypatch.setattr(
        payment_service,
        "write_audit",
        lambda *args, **kwargs: None,
    )

    payload = payment_service.create_payment(
        _DB(),
        user,
        {
            "price_amount": Decimal("50"),
            "price_currency": "usdttrc20",
            "pay_currency": "usdttrc20",
            "purpose": "deposit",
            "description": "USDT TRC20 deposit",
        },
        "127.0.0.1",
    )
    assert payload["pay_address"] == _FakeSettings.deposit_trc20_address
    assert payload["status"] in {"waiting", "pending"}
    assert added and added[0].pay_address == _FakeSettings.deposit_trc20_address


def test_credentials_for_uses_hosted_env_api_key(monkeypatch):
    settings = _FakeSettings()
    settings.nowpayments_api_key = "live-key-123456"
    settings.nowpayments_ipn_secret = "ipn"
    settings.nowpayments_payout_email = "pay@example.com"
    settings.nowpayments_payout_password = "secret"
    monkeypatch.setattr(payment_service, "get_settings", lambda: settings)
    monkeypatch.setattr(
        payment_service,
        "decrypt_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("bad key")),
    )
    row = SimpleNamespace(secret_nonce=b"n", secret_ciphertext=b"c", provider="nowpayments")
    credentials = payment_service._credentials_for(row)
    assert credentials["api_key"] == "live-key-123456"
    assert credentials["hosted"] is True
