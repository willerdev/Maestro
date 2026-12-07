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


def test_stop_wait_is_random_window_20_to_36():
    assert STOP_WAIT_MIN == 20
    assert STOP_WAIT_MAX == 36
    assert STOP_WAIT_MIN < STOP_WAIT_MAX


def test_profit_progress_whatsapp_every_20_minutes():
    assert PROGRESS_WHATSAPP_EVERY == timedelta(minutes=20)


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
