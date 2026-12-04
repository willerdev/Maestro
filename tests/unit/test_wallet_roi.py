from datetime import date
from decimal import Decimal

from app.services.asset_service import working_days_inclusive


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
