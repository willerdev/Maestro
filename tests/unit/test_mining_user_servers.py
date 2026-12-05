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


def test_server_payload_marks_expiring_soon():
    class Row:
        id = "11111111-1111-1111-1111-111111111111"
        account_id = None
        label = "Edge"
        ip_address = "198.51.100.8"
        specs = "2 vCPU"
        expires_at = datetime.now(timezone.utc) + timedelta(days=3)
        status = "active"
        note = ""
        created_at = datetime.now(timezone.utc)
        updated_at = datetime.now(timezone.utc)

    payload = server_payload(Row())
    assert payload["expiring_soon"] is True
    assert payload["days_left"] <= 3
    assert payload["status"] == "active"
