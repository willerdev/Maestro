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


def test_require_online_mining_server_blocks_when_offline(monkeypatch):
    from app.services import mining_server_service as svc

    monkeypatch.setattr(svc, "user_has_online_mining_server", lambda db, org_id, user_id: False)
    with pytest.raises(MiningServerError) as err:
        svc.require_online_mining_server(db=None, organization_id="o", user_id="u")
    assert err.value.status == 409
    assert "online" in err.value.detail.lower()


def test_require_online_mining_server_passes_when_online(monkeypatch):
    from app.services import mining_server_service as svc

    monkeypatch.setattr(svc, "user_has_online_mining_server", lambda db, org_id, user_id: True)
    svc.require_online_mining_server(db=None, organization_id="o", user_id="u")
