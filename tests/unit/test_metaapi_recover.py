from decimal import Decimal

from app.connectors.types import NormalizedAccount
from app.connectors.types import NormalizedQuote
from app.services.metaapi_recover import balance_from_deals, floating_profit, positions_from_deals, price_positions, recover_metaapi_book, snapshot_is_zero
from datetime import datetime, timezone


DEALS = [
    {"time": "2026-12-28T21:39:29.086Z", "type": "DEAL_TYPE_BALANCE", "profit": "198.45"},
    {
        "time": "2026-12-28T21:52:08.609Z",
        "type": "DEAL_TYPE_SELL",
        "entryType": "DEAL_ENTRY_IN",
        "positionId": "555001",
        "symbol": "XAUUSD",
        "volume": "0.01",
        "price": "3593.69",
        "profit": "0",
    },
]


def test_deal_history_rebuilds_the_open_gold_trade():
    rows = positions_from_deals(DEALS)
    assert len(rows) == 1
    assert rows[0].ticket == "555001"
    assert rows[0].symbol == "XAUUSD"
    assert rows[0].side == "sell"
    assert rows[0].volume == Decimal("0.01")
    assert rows[0].entry_price == Decimal("3593.69")


def test_deal_history_recovers_the_deposit_balance():
    assert balance_from_deals(DEALS) == Decimal("198.45")
    closed = DEALS + [
        {
            "time": "2026-12-28T22:10:00.000Z",
            "type": "DEAL_TYPE_BUY",
            "entryType": "DEAL_ENTRY_OUT",
            "positionId": "555001",
            "symbol": "XAUUSD",
            "volume": "0.01",
            "price": "3590.00",
            "profit": "3.69",
        }
    ]
    assert positions_from_deals(closed) == []
    assert balance_from_deals(closed) == Decimal("202.14")


def test_latest_deposit_wins_over_older_truncated_history():
    deals = [
        {"time": "2026-12-20T12:50:32.393Z", "type": "DEAL_TYPE_BALANCE", "profit": "1000.54"},
        {"time": "2026-12-25T10:23:39.990Z", "type": "DEAL_TYPE_BALANCE", "profit": "-687.22"},
        {"time": "2026-12-28T21:39:29.086Z", "type": "DEAL_TYPE_BALANCE", "profit": "198.45"},
        {
            "time": "2026-12-28T21:52:08.609Z",
            "type": "DEAL_TYPE_SELL",
            "entryType": "DEAL_ENTRY_IN",
            "positionId": "60441879910",
            "symbol": "XAUUSD",
            "volume": "0.01",
            "price": "3593.69",
            "profit": "0",
        },
    ]
    assert balance_from_deals(deals) == Decimal("198.45")
    rows = positions_from_deals(deals)
    assert len(rows) == 1
    assert rows[0].ticket == "60441879910"


def test_stale_zero_snapshot_is_replaced_from_deals():
    class Connector:
        name = "metaapi"

        def fetch_positions(self, credentials, refresh=False):
            return []

        def fetch_account(self, credentials, refresh=False):
            return NormalizedAccount(
                balance=Decimal("0"),
                equity=Decimal("0"),
                margin=Decimal("0"),
                free_margin=Decimal("0"),
                margin_level=None,
                currency="USD",
            )

        def fetch_deals(self, credentials, start, end):
            return DEALS

    info = NormalizedAccount(
        balance=Decimal("0"),
        equity=Decimal("0"),
        margin=Decimal("0"),
        free_margin=Decimal("0"),
        margin_level=None,
        currency="USD",
    )
    assert snapshot_is_zero(info)
    positions, recovered, changed = recover_metaapi_book(Connector(), {}, [], info)
    assert changed is True
    assert recovered.balance == Decimal("198.45")
    assert positions[0].ticket == "555001"


def test_open_sell_marks_live_profit_from_the_quote():
    assert floating_profit("sell", Decimal("13844.999"), Decimal("13843.982"), Decimal("0.2")) == Decimal("0.2034")

    class Connector:
        def fetch_quote(self, credentials, symbol, timeout=None):
            return NormalizedQuote(
                symbol=symbol,
                bid=Decimal("13843.982"),
                ask=Decimal("13844.100"),
                spread=Decimal("0.118"),
                tick_size=Decimal("0.001"),
                timestamp=datetime.now(timezone.utc),
                source="test",
            )

        def fetch_symbol_spec(self, credentials, symbol, timeout=None):
            return {"tick_size": "0.001", "tick_value": "0.001", "contract_size": "1"}

    rows = positions_from_deals(
        [
            {
                "time": "2026-12-29T02:27:00.000Z",
                "type": "DEAL_TYPE_SELL",
                "entryType": "DEAL_ENTRY_IN",
                "positionId": "777001",
                "symbol": "Volatility 15 (1s) Index",
                "volume": "0.2",
                "price": "13844.999",
                "profit": "0",
            }
        ]
    )
    priced = price_positions(Connector(), {}, rows)
    assert priced[0].current_price == Decimal("13843.982")
    assert priced[0].profit == Decimal("0.2034")
