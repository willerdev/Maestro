from datetime import datetime, timezone

from app.services.market_session import next_withdrawal_cycle, real_market_open, session_status


def test_london_session_is_open_on_a_weekday_morning():
    stamp = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    status = session_status(stamp)
    assert status["london"] is True
    assert real_market_open(stamp) is True


def test_weekend_closes_real_market_sessions():
    stamp = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    assert real_market_open(stamp) is False


def test_next_withdrawal_cycle_is_following_midnight_utc():
    stamp = datetime(2026, 12, 22, 3, 15, tzinfo=timezone.utc)
    assert next_withdrawal_cycle(stamp) == datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)


def test_asian_session_uses_tokyo_hours():
    stamp = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
    status = session_status(stamp)
    assert status["asian"] is True
    assert status["london"] is False


def test_christmas_closes_real_market_sessions():
    stamp = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    assert real_market_open(stamp) is False


def test_new_york_session_respects_standard_time():
    stamp = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)
    assert session_status(stamp)["new_york"] is True
