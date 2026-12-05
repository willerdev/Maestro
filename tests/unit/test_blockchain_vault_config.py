from app.blockchain.contract_config import minimum_deposit_atomic, official_token_ok
from app.blockchain.contract_config import VaultSettings


def test_minimum_deposit_atomic_uses_decimals():
    cfg = VaultSettings(
        enabled=True,
        network="anvil",
        rpc_url="http://127.0.0.1:8545",
        chain_id=31337,
        contract_address="0x1",
        token_address="0x2",
        token_decimals=6,
        token_symbol="USDT",
        explorer_url="",
        minimum_deposit_human="2000",
        confirmations=1,
        sync_from_block=0,
        abi=[],
        replace_legacy=True,
    )
    assert minimum_deposit_atomic(cfg) == 2_000_000_000


def test_official_token_rejects_unknown_mainnet_address():
    assert official_token_ok(1, "0xdAC17F958D2ee523a2206206994597C13D831ec7") is True
    assert official_token_ok(1, "0x0000000000000000000000000000000000000001") is False
    # Non-mainnet allows operator-set addresses for testnets/anvil.
    assert official_token_ok(31337, "0x5FbDB2315678afecb367f032d93F642f64180aa3") is True
