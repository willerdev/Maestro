from decimal import Decimal

from app.services.event_push_service import deal_level_hit, level_hit


def test_buy_stop_and_target_hits():
    assert level_hit("buy", Decimal("1.0800"), Decimal("1.0850"), Decimal("1.1200")) == "sl"
    assert level_hit("buy", Decimal("1.1200"), Decimal("1.0850"), Decimal("1.1200")) == "tp"
    assert level_hit("buy", Decimal("1.1000"), Decimal("1.0850"), Decimal("1.1200")) == ""


def test_sell_stop_and_target_hits():
    assert level_hit("sell", Decimal("1.1300"), Decimal("1.1250"), Decimal("1.0900")) == "sl"
    assert level_hit("sell", Decimal("1.0900"), Decimal("1.1250"), Decimal("1.0900")) == "tp"
    assert level_hit("sell", Decimal("1.1100"), Decimal("1.1250"), Decimal("1.0900")) == ""


def test_broker_deal_reason_marks_stop_and_target():
    stop, price = deal_level_hit(
        [{"positionId": "1001", "entryType": "DEAL_ENTRY_OUT", "reason": "DEAL_REASON_SL", "price": "1.0840"}],
        "1001",
        "buy",
        Decimal("1.0850"),
        Decimal("1.1200"),
    )
    assert stop == "sl"
    assert price == Decimal("1.0840")
    take, _price = deal_level_hit(
        [{"positionId": "1002", "entryType": "DEAL_ENTRY_OUT", "reason": "DEAL_REASON_TP", "price": "1.1210"}],
        "1002",
        "buy",
        Decimal("1.0850"),
        Decimal("1.1200"),
    )
    assert take == "tp"
