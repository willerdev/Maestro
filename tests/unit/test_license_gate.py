from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi import HTTPException
from starlette.requests import Request

from app.api.deps import get_principal
from app.core.config import get_settings
from app.services.license_service import device_fingerprint


def _request(path: str, headers: dict | None = None) -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": ("127.0.0.1", 12345),
        "server": ("test", 80),
    }
    return Request(scope)


def test_get_principal_blocks_unlicensed_protected_routes(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("REQUIRE_LICENSE", "true")
    get_settings.cache_clear()

    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), is_active=True)
    session = SimpleNamespace(id=uuid4(), user_id=user.id, revoked_at=None, expires_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc) + __import__("datetime").timedelta(hours=1))
    db = MagicMock()
    db.get.side_effect = [user, session]
    db.scalar.return_value = None

    monkeypatch.setattr("app.api.deps.decode_token", lambda _token: {"type": "access", "sub": str(user.id), "org": str(user.organization_id), "sid": str(session.id)})
    monkeypatch.setattr("app.api.deps.role_codes_for", lambda _db, _uid: ["TRADER"])
    monkeypatch.setattr("app.api.deps.is_licensed", lambda *_args, **_kwargs: False)

    request = _request("/api/v1/dashboard/summary", {"authorization": "Bearer x", "x-device-id": "computer-one-device"})
    try:
        get_principal(request, db)
        raise AssertionError("expected 402")
    except HTTPException as exc:
        assert exc.status_code == 402
        assert "License required" in exc.detail

    get_settings.cache_clear()
    monkeypatch.setenv("REQUIRE_LICENSE", "false")
    get_settings.cache_clear()


def test_license_status_path_is_exempt(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("REQUIRE_LICENSE", "true")
    get_settings.cache_clear()

    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), is_active=True)
    session = SimpleNamespace(
        id=uuid4(),
        user_id=user.id,
        revoked_at=None,
        expires_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc) + __import__("datetime").timedelta(hours=1),
    )
    db = MagicMock()
    db.get.side_effect = [user, session]

    monkeypatch.setattr("app.api.deps.decode_token", lambda _token: {"type": "access", "sub": str(user.id), "org": str(user.organization_id), "sid": str(session.id)})
    monkeypatch.setattr("app.api.deps.role_codes_for", lambda _db, _uid: ["TRADER"])
    called = {"license": False}

    def _licensed(*_a, **_k):
        called["license"] = True
        return False

    monkeypatch.setattr("app.api.deps.is_licensed", _licensed)

    request = _request("/api/v1/licenses/status", {"authorization": "Bearer x", "x-device-id": "computer-one-device"})
    principal = get_principal(request, db)
    assert principal.user is user
    assert called["license"] is False

    get_settings.cache_clear()
    monkeypatch.setenv("REQUIRE_LICENSE", "false")
    get_settings.cache_clear()


def test_device_fingerprint_helper_stable():
    assert device_fingerprint("computer-one-device")
