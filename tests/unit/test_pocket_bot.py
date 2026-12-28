from decimal import Decimal

from app.connectors.pocketoption import parse_candles
from app.services.pocket_bot_service import moving_average, next_stake_after_result, signal_from_close


def test_moving_average_buys_above_and_sells_below():
    closes = [Decimal("1.00")] * 19 + [Decimal("1.20")]
    average = moving_average(closes, 20)
    assert average is not None
    assert signal_from_close(Decimal("1.20"), average) == "buy"
    assert signal_from_close(Decimal("0.90"), average) == "sell"
    assert signal_from_close(average, average) == ""


def test_martingale_multiplies_until_gale_limit():
    stake, gale, soros, status = next_stake_after_result(
        recovery="martingale",
        result="loss",
        base_stake=Decimal("10"),
        current_stake=Decimal("10"),
        profit=Decimal("-10"),
        multiplier=Decimal("2"),
        gale_limit=2,
        gale_step=0,
        soros_step=0,
    )
    assert stake == Decimal("20.00")
    assert gale == 1
    assert soros == 0
    assert status == "recovering"
    stake, gale, soros, status = next_stake_after_result(
        recovery="martingale",
        result="loss",
        base_stake=Decimal("10"),
        current_stake=Decimal("20"),
        profit=Decimal("-20"),
        multiplier=Decimal("2"),
        gale_limit=2,
        gale_step=1,
        soros_step=0,
    )
    assert stake == Decimal("40.00")
    stake, gale, soros, status = next_stake_after_result(
        recovery="martingale",
        result="loss",
        base_stake=Decimal("10"),
        current_stake=Decimal("40"),
        profit=Decimal("-40"),
        multiplier=Decimal("2"),
        gale_limit=2,
        gale_step=2,
        soros_step=0,
    )
    assert stake == Decimal("10")
    assert gale == 0
    assert status == "waiting"


def test_soros_raises_after_win_and_resets_after_loss():
    stake, gale, soros, status = next_stake_after_result(
        recovery="soros",
        result="win",
        base_stake=Decimal("10"),
        current_stake=Decimal("10"),
        profit=Decimal("8"),
        multiplier=Decimal("2"),
        gale_limit=3,
        gale_step=0,
        soros_step=0,
    )
    assert stake == Decimal("18.00")
    assert soros == 1
    assert gale == 0
    stake, gale, soros, status = next_stake_after_result(
        recovery="soros",
        result="loss",
        base_stake=Decimal("10"),
        current_stake=Decimal("18"),
        profit=Decimal("-18"),
        multiplier=Decimal("2"),
        gale_limit=3,
        gale_step=0,
        soros_step=1,
    )
    assert stake == Decimal("10")
    assert soros == 0
    assert status == "waiting"


def test_parse_candles_reads_pocket_history_rows():
    rows = parse_candles({"candles": [[100, 1.1, 1.2, 1.3, 1.0], [160, 1.2, 1.1, 1.25, 1.05]]}, 60)
    assert len(rows) == 2
    assert rows[0]["close"] == "1.2"
    assert rows[1]["close"] == "1.1"


def test_bot_payload_refresh_is_thirty_seconds():
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services.pocket_bot_service import bot_payload

    account = SimpleNamespace(id=uuid4())
    assert bot_payload(None, account)["refresh_seconds"] == 30


def test_pocket_page_refresh_interval_is_thirty_seconds():
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "mobile" / "src" / "PocketBotScreen.tsx"
    text = source.read_text()
    assert "export const POCKET_REFRESH_MS = 30000" in text
    assert "POCKET_REFRESH_MS - ((Date.now() - started) % POCKET_REFRESH_MS)" in text
