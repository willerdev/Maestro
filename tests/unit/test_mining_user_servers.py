from datetime import datetime, timedelta, timezone

import pytest

from app.services.mining_server_service import MiningServerError, server_payload, validate_server_fields


def test_validate_server_fields_accepts_ip_specs_and_future_date():
    ip, specs, ends = validate_server_fields(
        ip_address="203.0.113.10",
        specs="4 vCPU · 8 GB RAM",
        expires_at=(datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat(),
    )
    assert ip == "203.0.113.10"
    assert "8 GB" in specs
    assert ends > datetime.now(timezone.utc)


def test_validate_server_fields_rejects_bad_ip_and_past_date():
    with pytest.raises(MiningServerError):
        validate_server_fields(ip_address="not-an-ip", specs="8 GB", expires_at="2099-01-01")
    with pytest.raises(MiningServerError):
        validate_server_fields(ip_address="203.0.113.10", specs="", expires_at="2099-01-01")
    with pytest.raises(MiningServerError):
        validate_server_fields(ip_address="203.0.113.10", specs="8 GB", expires_at="2020-01-01")


def test_server_payload_marks_expiring_soon_and_online():
    now = datetime.now(timezone.utc)

    class Row:
        id = "11111111-1111-1111-1111-111111111111"
        account_id = None
        label = "Edge"
        ip_address = "198.51.100.8"
        specs = "2 vCPU"
        expires_at = now + timedelta(days=3)
        status = "active"
        note = ""
        hostname = "WIN-EDGE"
        platform = "Windows"
        cpu_model = "Xeon"
        cpu_cores = 4
        cpu_percent = 22
        ram_total_mb = 8192
        ram_used_mb = 2048
        ram_percent = 25
        disk_total_gb = 100
        disk_used_gb = 40
        hashrate = 1200
        mining_active = True
        agent_version = "1.0.0"
        agent_token = "secret"
        last_seen = now
        created_at = now
        updated_at = now

    payload = server_payload(Row(), now=now)
    assert payload["expiring_soon"] is True
    assert payload["days_left"] <= 3
    assert payload["status"] == "active"
    assert payload["online"] is True
    assert payload["cpu_cores"] == 4
    assert "agent_token" not in payload
    assert server_payload(Row(), now=now, include_token=True)["agent_token"] == "secret"


def test_reveal_agent_token_returns_existing_token(monkeypatch):
    from app.services import mining_server_service as svc

    class Row:
        agent_token = "keep-me"
        updated_at = None

    row = Row()
    monkeypatch.setattr(svc, "_owned_server", lambda db, user, server_id: row)
    monkeypatch.setattr(svc, "server_payload", lambda r, include_token=False, now=None: {"agent_token": r.agent_token if include_token else None})

    out = svc.reveal_agent_token(db=None, user=object(), server_id="11111111-1111-1111-1111-111111111111")
    assert out["agent_token"] == "keep-me"
    assert row.agent_token == "keep-me"


def test_reveal_agent_token_mints_when_missing(monkeypatch):
    from app.services import mining_server_service as svc

    class Row:
        agent_token = "   "
        updated_at = None

    row = Row()
    monkeypatch.setattr(svc, "_owned_server", lambda db, user, server_id: row)
    monkeypatch.setattr(svc, "_new_agent_token", lambda: "minted-token")
    monkeypatch.setattr(svc, "server_payload", lambda r, include_token=False, now=None: {"agent_token": r.agent_token if include_token else None})

    class FakeDb:
        def flush(self):
            return None

    out = svc.reveal_agent_token(db=FakeDb(), user=object(), server_id="11111111-1111-1111-1111-111111111111")
    assert out["agent_token"] == "minted-token"
    assert row.agent_token == "minted-token"
