from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from app.services.flash_yield_service import (
    MIN_DEPOSIT,
    PROGRESS_WHATSAPP_EVERY,
    STOP_WAIT_MAX,
    STOP_WAIT_MIN,
    progress_fraction,
)


def test_minimum_wallet_transfer_is_100():
    assert MIN_DEPOSIT == Decimal("100")


def test_default_path_duration_is_28_hours():
    from app.services.flash_yield_service import DURATION, DURATION_HOURS

    assert DURATION_HOURS == 28
    assert DURATION.total_seconds() == 28 * 3600


def test_view_wallet_unlock_is_700():
    from app.services.flash_yield_service import VIEW_WALLET_MIN

    assert VIEW_WALLET_MIN == Decimal("700")


def test_access_for_view_grant_is_read_only(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services import flash_yield_service as fy

    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), flash_yield_view=True, flash_yield_trade=False)
    monkeypatch.setattr(fy, "ensure_table", lambda db: None)
    monkeypatch.setattr(fy, "_wallet_usdt", lambda db, u: Decimal("50"))

    class _DB:
        def scalar(self, *_a, **_k):
            return None

    access = fy.access_for(_DB(), user, ["TRADER"])
    assert access["visible"] is True
    assert access["view_grant"] is True
    assert access["trade_grant"] is False
    assert access["can_trade"] is False
    assert access["can_share"] is False
    assert access["wallet_unlock"] is False


def test_access_for_trade_grant_can_trade(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services import flash_yield_service as fy

    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), flash_yield_view=True, flash_yield_trade=True)
    monkeypatch.setattr(fy, "ensure_table", lambda db: None)
    monkeypatch.setattr(fy, "_wallet_usdt", lambda db, u: Decimal("0"))

    class _DB:
        def scalar(self, *_a, **_k):
            return None

    access = fy.access_for(_DB(), user, ["TRADER"])
    assert access["visible"] is True
    assert access["trade_grant"] is True
    assert access["can_trade"] is True
    assert access["can_share"] is False


def test_access_for_admin_can_share(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services import flash_yield_service as fy

    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), flash_yield_view=False)
    monkeypatch.setattr(fy, "ensure_table", lambda db: None)
    monkeypatch.setattr(fy, "_wallet_usdt", lambda db, u: Decimal("0"))

    class _DB:
        def scalar(self, *_a, **_k):
            return None

    access = fy.access_for(_DB(), user, ["SUPER_ADMIN"])
    assert access["visible"] is True
    assert access["can_share"] is True
    assert access["can_trade"] is True


def test_access_for_wallet_700_unlocks_trade(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services import flash_yield_service as fy

    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), flash_yield_view=False)
    monkeypatch.setattr(fy, "ensure_table", lambda db: None)
    monkeypatch.setattr(fy, "_wallet_usdt", lambda db, u: Decimal("700"))

    class _DB:
        def scalar(self, *_a, **_k):
            return None

    access = fy.access_for(_DB(), user, ["TRADER"])
    assert access["visible"] is True
    assert access["wallet_unlock"] is True
    assert access["can_trade"] is True


def test_access_for_locked_without_grant_or_funds(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services import flash_yield_service as fy

    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), flash_yield_view=False)
    monkeypatch.setattr(fy, "ensure_table", lambda db: None)
    monkeypatch.setattr(fy, "_wallet_usdt", lambda db, u: Decimal("100"))

    class _DB:
        def scalar(self, *_a, **_k):
            return None

    access = fy.access_for(_DB(), user, ["TRADER"])
    assert access["visible"] is False
    assert access["can_trade"] is False
    assert "700" in access["reason"]


def test_stop_wait_is_random_window_20_to_36():
    assert STOP_WAIT_MIN == 20
    assert STOP_WAIT_MAX == 36
    assert STOP_WAIT_MIN < STOP_WAIT_MAX


def test_profit_progress_whatsapp_every_hour():
    assert PROGRESS_WHATSAPP_EVERY == timedelta(hours=1)


def test_wallet_labels_flash_yield_deposit_and_withdraw():
    from types import SimpleNamespace

    from app.services.asset_service import credit_label

    deposit = SimpleNamespace(direction="flash_yield", provider_id="", note="Flash Yield wallet transfer", order_id="FY1")
    withdraw = SimpleNamespace(direction="deposit", provider_id="flash_yield", note="Early exit", order_id="FYOUT1")
    assert credit_label(deposit) == ("flash_yield", "Flash Yield deposit")
    assert credit_label(withdraw) == ("flash_yield_withdraw", "Flash Yield withdraw")


def test_whatsapp_tx_message_includes_deposit_and_withdraw_fields():
    from app.services.whatsapp_service import format_money_tx_message

    deposit = format_money_tx_message(
        title="Flash Yield deposit",
        email="a@b.com",
        amount="100",
        status="open",
        tx_id="abc",
        address="TXYZ",
    )
    stop = format_money_tx_message(
        title="Flash Yield stop requested",
        email="a@b.com",
        amount="150",
        status="stopping",
        tx_hash="0xdead",
    )
    assert "Flash Yield deposit" in deposit and "Tx id: abc" in deposit
    assert "Flash Yield stop requested" in stop and "Status: stopping" in stop


def test_flash_yield_whatsapp_includes_korea_number(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services import whatsapp_service as wa

    monkeypatch.setattr(
        wa,
        "get_settings",
        lambda: SimpleNamespace(
            flash_yield_admin_phone="+256767532251",
            flash_yield_whatsapp_phones="+82 10-7713-7754",
            reawap_api_key="",
        ),
    )
    monkeypatch.setattr(wa, "_whatsapp_secret", lambda db, org: {})
    phones = wa.flash_yield_phones(SimpleNamespace(), uuid4())
    assert "+256767532251" in phones
    assert "+821077137754" in phones
    assert phones[0] == "+256767532251"


def test_whatsapp_idempotency_key_strips_plus_and_colon():
    from app.services.whatsapp_service import _idempotency_key

    key = _idempotency_key("fy-progress-abc:+821077137754")
    assert ":" not in key
    assert "+" not in key
    assert key == "fy-progress-abc-821077137754"
    assert len(key) <= 100


def test_progress_starts_and_ends_correctly():
    seed = 42
    assert progress_fraction(0.0, seed) == 0.0
    assert progress_fraction(1.0, seed) == 1.0


def test_progress_is_non_uniform_across_seeds():
    mid_a = progress_fraction(0.5, 11)
    mid_b = progress_fraction(0.5, 99)
    assert 0.0 < mid_a < 1.0
    assert 0.0 < mid_b < 1.0
    assert mid_a != mid_b


def test_early_exit_payout_is_principal_plus_half_profit():
    principal = Decimal("100")
    current = Decimal("140")
    profit = current - principal
    payout = principal + profit / Decimal("2")
    assert payout == Decimal("120")


def test_complete_payout_is_double():
    principal = Decimal("50.5")
    assert (principal * 2).quantize(Decimal("0.00000001")) == Decimal("101.00000000")


def test_stop_countdown_remaining_uses_stopping_until():
    from types import SimpleNamespace

    from app.services.flash_yield_service import _snapshot

    now = datetime.now(timezone.utc)
    row = SimpleNamespace(
        status="stopping",
        started_at=now - timedelta(hours=1),
        ends_at=now + timedelta(hours=6),
        stopping_until=now + timedelta(minutes=25),
        principal=Decimal("500"),
        payout_amount=Decimal("0"),
        curve_seed=7,
    )
    snap = _snapshot(row, now)
    assert snap["phase"] == "stopping"
    assert 24 * 60 <= snap["stopping_remaining_seconds"] <= 25 * 60


def test_soft_reset_pulls_live_730_path_to_about_1090_with_9h_left():
    from types import SimpleNamespace

    from app.services.flash_yield_service import (
        SOFT_RESET_AT,
        SOFT_RESET_REMAINING,
        SOFT_RESET_VALUE,
        _snapshot,
    )

    now = SOFT_RESET_AT + timedelta(seconds=5)
    row = SimpleNamespace(
        status="open",
        started_at=SOFT_RESET_AT - timedelta(hours=21),
        ends_at=SOFT_RESET_AT + timedelta(hours=6),
        stopping_until=None,
        principal=Decimal("730"),
        payout_amount=Decimal("0"),
        curve_seed=42,
    )
    snap = _snapshot(row, now)
    value = Decimal(snap["current_value"])
    assert abs(value - SOFT_RESET_VALUE) < Decimal("1.5")
    assert Decimal(snap["profit"]) == value - Decimal("730")
    assert abs(int(snap["remaining_seconds"]) - int(SOFT_RESET_REMAINING.total_seconds())) <= 10


def test_analysis_pause_windows_are_one_hour_every_two_hour_run():
    from app.services.flash_yield_service import ANALYSIS_PAUSE, ANALYSIS_RUN, SOFT_RESET_AT, _analysis_pauses

    started = datetime(2026, 12, 9, 15, 10, tzinfo=timezone.utc)
    ends = SOFT_RESET_AT + timedelta(hours=9)
    schedule_from = SOFT_RESET_AT
    windows = _analysis_pauses(started, ends, seed=99, schedule_from=schedule_from)
    assert windows
    first_start, first_end = windows[0]
    assert timedelta(0) <= first_start - schedule_from <= ANALYSIS_PAUSE
    assert first_end - first_start == ANALYSIS_PAUSE or first_end == ends
    if len(windows) > 1:
        gap = windows[1][0] - windows[0][1]
        assert gap == ANALYSIS_RUN


def test_analysis_phase_freezes_term_message():
    from types import SimpleNamespace

    from app.services.flash_yield_service import ANALYSIS_MESSAGE, SOFT_RESET_AT, _analysis_pauses, _snapshot

    started = SOFT_RESET_AT - timedelta(hours=21)
    ends = SOFT_RESET_AT + timedelta(hours=9)
    pauses = _analysis_pauses(started, ends, seed=7, schedule_from=SOFT_RESET_AT)
    assert pauses
    pause_start, pause_end = pauses[0]
    now = pause_start + timedelta(minutes=10)
    assert now < pause_end
    row = SimpleNamespace(
        status="open",
        started_at=started,
        ends_at=ends,
        stopping_until=None,
        principal=Decimal("730"),
        payout_amount=Decimal("0"),
        curve_seed=7,
    )
    snap = _snapshot(row, now)
    assert snap["phase"] == "analysis"
    assert snap["term"] == ANALYSIS_MESSAGE
    assert int(snap["analysis_remaining_seconds"]) > 0


def test_weekend_hold_is_sat_01_to_mon_01_kampala():
    from app.services.flash_yield_service import DESK_TZ, WEEKEND_MESSAGE, _weekend_holds

    # Friday afternoon UTC through next Tuesday → includes one Sat→Mon Kampala hold.
    started = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
    ends = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
    windows = _weekend_holds(started, ends)
    assert len(windows) == 1
    pause_start, pause_end = windows[0]
    local_start = pause_start.astimezone(DESK_TZ)
    local_end = pause_end.astimezone(DESK_TZ)
    assert local_start.weekday() == 5 and local_start.hour == 1
    assert local_end.weekday() == 0 and local_end.hour == 1
    assert "forex" not in WEEKEND_MESSAGE.lower()


def test_weekend_phase_pauses_value_with_generic_message():
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from app.services.flash_yield_service import WEEKEND_MESSAGE, _snapshot

    kampala = ZoneInfo("Africa/Kampala")
    # Saturday 10:00 Kampala during the hold window.
    now = datetime(2026, 12, 13, 10, 0, tzinfo=kampala).astimezone(timezone.utc)
    started = datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)
    ends = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    row = SimpleNamespace(
        status="open",
        started_at=started,
        ends_at=ends,
        stopping_until=None,
        principal=Decimal("2158"),
        payout_amount=Decimal("0"),
        curve_seed=11,
    )
    mid = _snapshot(row, now)
    later = _snapshot(row, now + timedelta(hours=2))
    assert mid["phase"] == "weekend"
    assert mid["term"] == WEEKEND_MESSAGE
    assert mid["current_value"] == later["current_value"]
    assert int(mid["analysis_remaining_seconds"]) > 0


def test_path_ends_extends_through_weekend_hold():
    from types import SimpleNamespace

    from app.services.flash_yield_service import DURATION, _path_ends

    started = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)
    row = SimpleNamespace(
        status="open",
        started_at=started,
        ends_at=started + DURATION,
        principal=Decimal("1000"),
        curve_seed=1,
        paused_from=None,
        paused_until=None,
    )
    ends = _path_ends(row, started + timedelta(hours=1))
    assert ends > started + DURATION
    assert (ends - started).total_seconds() >= DURATION.total_seconds() + 48 * 3600 - 1


def test_manual_hold_freezes_value_for_two_hours():
    from types import SimpleNamespace

    from app.services.flash_yield_service import HOLD_MESSAGE, _snapshot

    now = datetime(2026, 12, 14, 7, 30, tzinfo=timezone.utc)
    started = datetime(2026, 12, 11, 9, 16, tzinfo=timezone.utc)
    ends = datetime(2026, 12, 14, 15, 16, tzinfo=timezone.utc)
    row = SimpleNamespace(
        status="open",
        started_at=started,
        ends_at=ends,
        stopping_until=None,
        paused_from=now,
        paused_until=now + timedelta(hours=2),
        principal=Decimal("2158"),
        payout_amount=Decimal("0"),
        curve_seed=11,
    )
    mid = _snapshot(row, now + timedelta(minutes=5))
    later = _snapshot(row, now + timedelta(hours=1))
    assert mid["phase"] == "hold"
    assert mid["term"] == HOLD_MESSAGE
    assert mid["current_value"] == later["current_value"]
    assert 3500 <= int(mid["analysis_remaining_seconds"]) <= 7200


def test_next_monday_resume_is_kampala_0100():
    from zoneinfo import ZoneInfo

    from app.services.flash_yield_service import next_monday_resume

    kampala = ZoneInfo("Africa/Kampala")
    friday = datetime(2026, 12, 18, 22, 4, tzinfo=kampala)
    resume = next_monday_resume(friday).astimezone(kampala)
    assert resume.weekday() == 0
    assert resume.hour == 1
    assert resume.day == 21


def test_hold_locks_stop_during_manual_monday_pause():
    from types import SimpleNamespace

    from app.services.flash_yield_service import hold_locks_exit

    now = datetime(2026, 12, 18, 19, 10, tzinfo=timezone.utc)
    row = SimpleNamespace(
        status="open",
        started_at=datetime(2026, 12, 18, 13, 30, tzinfo=timezone.utc),
        ends_at=datetime(2026, 12, 21, 19, 30, tzinfo=timezone.utc),
        paused_from=now,
        paused_until=datetime(2026, 12, 20, 22, 0, tzinfo=timezone.utc),
        principal=Decimal("11750"),
        curve_seed=1,
    )
    assert hold_locks_exit(row, now + timedelta(hours=1)) is True
    assert hold_locks_exit(row, datetime(2026, 12, 20, 22, 0, tzinfo=timezone.utc)) is False


def test_manual_hold_keeps_marked_value():
    from types import SimpleNamespace

    from app.services.flash_yield_service import _snapshot

    now = datetime(2026, 12, 18, 19, 5, tzinfo=timezone.utc)
    row = SimpleNamespace(
        status="open",
        started_at=datetime(2026, 12, 18, 13, 30, tzinfo=timezone.utc),
        ends_at=datetime(2026, 12, 21, 19, 30, tzinfo=timezone.utc),
        stopping_until=None,
        paused_from=now,
        paused_until=datetime(2026, 12, 20, 22, 0, tzinfo=timezone.utc),
        principal=Decimal("11750"),
        payout_amount=Decimal("0"),
        last_marked_value=Decimal("13145.25809475"),
        curve_seed=11,
    )
    snap = _snapshot(row, now + timedelta(hours=2))
    assert snap["phase"] == "hold"
    assert snap["current_value"] == "13145.25809475"
