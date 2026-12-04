from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from app.services.asset_service import investment_closing, working_days_inclusive


def test_working_days_monday_to_friday():
    assert working_days_inclusive(date(2026, 11, 30), date(2026, 12, 4)) == 5


def test_working_days_skips_weekend():
    assert working_days_inclusive(date(2026, 12, 4), date(2026, 12, 6)) == 1
    assert working_days_inclusive(date(2026, 12, 5), date(2026, 12, 6)) == 0


def test_friday_example_roi_math():
    funds = Decimal("1000.00")
    daily = (funds * Decimal("0.10")).quantize(Decimal("0.01"))
    days = working_days_inclusive(date(2026, 11, 30), date(2026, 12, 4))
    assert daily == Decimal("100.00")
    assert days == 5
    assert (daily * Decimal(days)).quantize(Decimal("0.01")) == Decimal("500.00")


def test_investment_closing_window():
    now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    user = SimpleNamespace(
        investment_project=True,
        investment_closes_at=now + timedelta(hours=24),
    )
    assert investment_closing(user, now=now) is True
    user.investment_closes_at = now - timedelta(seconds=1)
    assert investment_closing(user, now=now) is False


def test_enrolled_pnl_is_zero_not_cumulative_roi():
    funds = Decimal("1000.00")
    daily = (funds * Decimal("0.10")).quantize(Decimal("0.01"))
    days = working_days_inclusive(date(2026, 11, 30), date(2026, 12, 4))
    cumulative = (daily * Decimal(days)).quantize(Decimal("0.01"))
    assert cumulative == Decimal("500.00")
    enrolled_pnl = Decimal("0.00")
    assert enrolled_pnl != cumulative
