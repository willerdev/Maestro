from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from app.services.whatsapp_service import (
    WhatsAppError,
    _normalize_phone,
    send_whatsapp,
    whatsapp_status,
)


def test_normalize_phone_accepts_international_and_local_digits():
    assert _normalize_phone("+254 712 345 678") == "+254712345678"
    assert _normalize_phone("254712345678") == "+254712345678"
    assert _normalize_phone("00 254712345678") == "+254712345678"
    assert _normalize_phone("short") == ""


def test_whatsapp_status_unconfigured():
    db = MagicMock()
    db.scalar.return_value = None
    status = whatsapp_status(db, uuid4())
    assert status["configured"] is False
    assert status["provider"] == "reawap"
    assert status["docs"].startswith("https://reawap.com")


def test_send_whatsapp_posts_to_reawap():
    org = uuid4()
    user = SimpleNamespace(id=uuid4(), organization_id=org)
    db = MagicMock()
    db.scalar.return_value = None

    with patch("app.services.whatsapp_service.api_key_for", return_value="rw_live_testdummykey123"):
        with patch("app.services.whatsapp_service._whatsapp_breaker") as breaker:
            response = MagicMock()
            response.status_code = 202
            response.content = b'{"id":"msg1","status":"queued"}'
            response.json.return_value = {"id": "msg1", "status": "queued"}
            breaker.call.side_effect = lambda fn: fn()
            with patch("httpx.Client") as client_cls:
                client = client_cls.return_value.__enter__.return_value
                client.post.return_value = response
                body = send_whatsapp(db, org, to="+254712345678", text="Hello from Maestro")
    assert body["id"] == "msg1"
    assert body["status"] == "queued"
    args, kwargs = client.post.call_args
    assert args[0].endswith("/messages")
    assert kwargs["json"]["to"] == "+254712345678"
    assert kwargs["headers"]["Authorization"].startswith("Bearer rw_live_")


def test_send_whatsapp_requires_key():
    db = MagicMock()
    with patch("app.services.whatsapp_service.api_key_for", return_value=""):
        try:
            send_whatsapp(db, uuid4(), to="+254712345678", text="hi")
            raise AssertionError("expected error")
        except WhatsAppError as exc:
            assert exc.status == 400
            assert "key" in exc.detail.lower()


def test_send_whatsapp_maps_http_errors():
    db = MagicMock()
    with patch("app.services.whatsapp_service.api_key_for", return_value="rw_live_testdummykey123"):
        with patch("app.services.whatsapp_service._whatsapp_breaker") as breaker:
            response = MagicMock(spec=httpx.Response)
            response.status_code = 422
            response.content = b'{"code":"not_on_whatsapp"}'
            response.json.return_value = {"code": "not_on_whatsapp"}
            breaker.call.side_effect = lambda fn: response
            try:
                send_whatsapp(db, uuid4(), to="+254700000000", text="hi")
                raise AssertionError("expected error")
            except WhatsAppError as exc:
                assert exc.status == 422
                assert "not_on_whatsapp" in exc.detail
