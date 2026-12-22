from app.services.tronscan_service import TronscanError, normalize_tx_hash, tronscan_address_url, tronscan_tx_url


def test_normalize_tx_hash_accepts_hex():
    digest = "a" * 64
    assert normalize_tx_hash(digest) == digest
    assert normalize_tx_hash("0x" + digest) == digest


def test_normalize_tx_hash_rejects_short():
    try:
        normalize_tx_hash("abc")
        assert False, "expected TronscanError"
    except TronscanError as exc:
        assert exc.status == 400


def test_tronscan_urls():
    digest = "b" * 64
    assert tronscan_tx_url(digest).endswith(digest)
    assert "TQQT" in tronscan_address_url("TQQT6kXxuvdbkW9thqQiTQobDno7sUFy7J")
