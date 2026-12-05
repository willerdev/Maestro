from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings

_ABI_PATH = Path(__file__).resolve().parents[1] / "contracts" / "MinimumDepositVault.json"

# Official mainnet stablecoin addresses (never trust name/symbol alone).
OFFICIAL_TOKENS = {
    # Ethereum mainnet USDT (Tether)
    1: {
        "USDT": {
            "address": "0xdAC17F958D2ee523a2206206994597C13D831ec7",
            "decimals": 6,
        },
        "USDC": {
            "address": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
            "decimals": 6,
        },
    },
    # Sepolia has no canonical USDT; require explicit TOKEN_ADDRESS for testnets.
}


@dataclass(frozen=True)
class VaultSettings:
    enabled: bool
    network: str
    rpc_url: str
    chain_id: int
    contract_address: str
    token_address: str
    token_decimals: int
    token_symbol: str
    explorer_url: str
    minimum_deposit_human: str
    confirmations: int
    sync_from_block: int
    abi: list
    replace_legacy: bool


def _load_abi() -> list:
    if not _ABI_PATH.exists():
        return []
    payload = json.loads(_ABI_PATH.read_text(encoding="utf-8"))
    return list(payload.get("abi") or [])


@lru_cache
def vault_settings() -> VaultSettings:
    settings = get_settings()
    abi = _load_abi()
    configured = bool(settings.blockchain_rpc_url.strip() and settings.contract_address.strip() and settings.token_address.strip() and abi)
    return VaultSettings(
        enabled=configured and settings.blockchain_vault_enabled,
        network=settings.blockchain_network.strip() or "unconfigured",
        rpc_url=settings.blockchain_rpc_url.strip(),
        chain_id=int(settings.chain_id or 0),
        contract_address=settings.contract_address.strip(),
        token_address=settings.token_address.strip(),
        token_decimals=int(settings.token_decimals or 6),
        token_symbol=settings.token_symbol.strip() or "USDT",
        explorer_url=settings.explorer_url.strip().rstrip("/"),
        minimum_deposit_human=settings.vault_minimum_deposit.strip() or "2000",
        confirmations=max(1, int(settings.blockchain_confirmations or 1)),
        sync_from_block=max(0, int(settings.blockchain_sync_from_block or 0)),
        abi=abi,
        replace_legacy=bool(settings.blockchain_replace_legacy),
    )


def vault_configured() -> bool:
    return vault_settings().enabled


def clear_vault_settings_cache() -> None:
    vault_settings.cache_clear()


def minimum_deposit_atomic(cfg: VaultSettings | None = None) -> int:
    conf = cfg or vault_settings()
    human = conf.minimum_deposit_human.replace(",", "").strip() or "2000"
    whole, _, frac = human.partition(".")
    frac = (frac + ("0" * conf.token_decimals))[: conf.token_decimals]
    return int(whole or "0") * (10 ** conf.token_decimals) + int(frac or "0")


def official_token_ok(chain_id: int, token_address: str) -> bool:
    """Reject unknown mainnet tokens; allow explicit addresses on non-mainnet for testing."""
    token = (token_address or "").strip().lower()
    if not token.startswith("0x") or len(token) != 42:
        return False
    catalog = OFFICIAL_TOKENS.get(int(chain_id))
    if catalog is None:
        # Testnets / Anvil: operator must set TOKEN_ADDRESS deliberately.
        return True
    return any(row["address"].lower() == token for row in catalog.values())
