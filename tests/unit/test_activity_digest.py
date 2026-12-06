from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.services.activity_digest_service import DEFAULT_ADMIN_PHONE, build_report, digest_settings
from app.services.whatsapp_notice_service import CATEGORIES, category_allowed


def test_default_admin_phone_is_uganda():
    assert DEFAULT_ADMIN_PHONE == "+256767532251"


def test_digest_settings_default_phone():
    db = MagicMock()
    db.scalar.return_value = None
    body = digest_settings(db, uuid4())
    assert body["admin_phone"] == DEFAULT_ADMIN_PHONE
    assert body["summary_hours"] == 2
    assert body["full_hours"] == 24


def test_build_report_groups_actions():
    org = uuid4()
    user_id = uuid4()
    now = datetime.now(timezone.utc)
    rows = [
        SimpleNamespace(
            action="login",
            actor_user_id=user_id,
            created_at=now - timedelta(minutes=10),
        ),
        SimpleNamespace(
            action="asset_deposit_posted",
            actor_user_id=user_id,
            created_at=now - timedelta(minutes=5),
        ),
        SimpleNamespace(
            action="pcoin_conversion_completed",
            actor_user_id=user_id,
            created_at=now - timedelta(minutes=1),
        ),
    ]
    db = MagicMock()
    db.scalars.side_effect = [
        MagicMock(all=lambda: rows),
        MagicMock(all=lambda: []),
    ]
    db.get.return_value = SimpleNamespace(email="admin@example.com")
    text = build_report(db, org, kind="summary", since=now - timedelta(hours=2), now=now)
    assert "Maestro summary" in text
    assert "Logins: 1" in text
    assert "Deposits: 1" in text
    assert "Conversions: 1" in text


def test_category_allowed_respects_prefs():
    row = SimpleNamespace(
        enabled=True,
        phone="+256767532251",
        pref_logins=False,
        pref_deposits=True,
        pref_withdrawals=True,
        pref_fees=True,
        pref_contracts=True,
        pref_mining=True,
        pref_conversions=True,
        pref_support=True,
    )
    assert category_allowed(row, "deposits") is True
    assert category_allowed(row, "logins") is False
    assert set(CATEGORIES) >= {"logins", "deposits", "conversions", "support"}


def test_tick_digests_sends_when_due():
    from app.services.activity_digest_service import tick_digests

    org = SimpleNamespace(id=uuid4())
    db = MagicMock()
    db.scalars.return_value.all.return_value = [org]
    with patch("app.services.activity_digest_service.api_key_for", return_value="rw_live_testkey123"):
        with patch("app.services.activity_digest_service.digest_settings", return_value={
            "admin_phone": DEFAULT_ADMIN_PHONE,
            "enabled": True,
            "summary_hours": 2,
            "full_hours": 24,
            "last_summary_at": "",
            "last_full_at": "",
        }):
            with patch("app.services.activity_digest_service._digest_secret", return_value={"admin_phone": DEFAULT_ADMIN_PHONE, "enabled": True}):
                with patch("app.services.activity_digest_service._send_report", return_value=True) as send:
                    with patch("app.services.activity_digest_service._write_digest_secret"):
                        sent = tick_digests(db)
    assert sent["summary"] == 1
    assert sent["full"] == 1
    assert send.call_count == 2
