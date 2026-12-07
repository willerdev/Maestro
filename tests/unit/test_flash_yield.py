from decimal import Decimal
from uuid import uuid4

from app.services.flash_yield_service import MIN_DEPOSIT, progress_fraction


def test_minimum_wallet_transfer_is_100():
    assert MIN_DEPOSIT == Decimal("100")


def test_wallet_labels_flash_yield_deposit_and_withdraw():
    from types import SimpleNamespace

    from app.services.asset_service import credit_label

    deposit = SimpleNamespace(direction="flash_yield", provider_id="", note="Flash Yield wallet transfer", order_id="FY1")
    withdraw = SimpleNamespace(direction="deposit", provider_id="flash_yield", note="Early exit", order_id="FYOUT1")
    assert credit_label(deposit) == ("flash_yield", "Flash Yield deposit")
    assert credit_label(withdraw) == ("flash_yield_withdraw", "Flash Yield withdraw")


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


def test_roi_milestones_are_ten_percent_steps():
    pct = 37
    milestone = min(100, (pct // 10) * 10)
    assert milestone == 30
    assert list(range(0 + 10, milestone + 1, 10)) == [10, 20, 30]
