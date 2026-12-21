from app.services.notify_pref_service import deposit_credited_message
from app.services.whatsapp_service import normalize_phone


def test_deposit_message_says_funds_are_available():
    text = deposit_credited_message("25.5", "usdttrc20")
    assert text == "Your deposit of 25.5 USDT is in your wallet and available to use."
    assert "admin" not in text.lower()
    assert "approv" not in text.lower()


def test_normalize_phone_requires_international_digits():
    assert normalize_phone("+254 712 345 678") == "+254712345678"
    assert normalize_phone("123") == ""
