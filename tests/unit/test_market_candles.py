from app.services.market_candles import deriv_symbol, yahoo_symbol


def test_deriv_symbol_maps_mt5_names():
    assert deriv_symbol("Volatility 25 Index") == "R_25"
    assert deriv_symbol("Volatility 15 (1s) Index") == "1HZ15V"
    assert deriv_symbol("Jump 25 Index") == "JD25"
    assert deriv_symbol("XAUUSD") == "frxXAUUSD"
    assert deriv_symbol("EURUSD") == "frxEURUSD"


def test_yahoo_symbol_covers_gold_and_forex_only():
    assert yahoo_symbol("XAUUSD") == "GC=F"
    assert yahoo_symbol("EURUSD") == "EURUSD=X"
    assert yahoo_symbol("Volatility 25 Index") is None
