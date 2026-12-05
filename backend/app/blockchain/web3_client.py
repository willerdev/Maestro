from __future__ import annotations

from functools import lru_cache

from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

from app.blockchain.contract_config import VaultSettings, vault_settings


class BlockchainError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(detail)


@lru_cache
def get_web3(rpc_url: str = "", chain_id: int = 0) -> Web3:
    conf = vault_settings()
    url = rpc_url or conf.rpc_url
    if not url:
        raise BlockchainError(503, "Blockchain RPC is not configured")
    w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 30}))
    # BNB / Polygon style networks may need POA middleware.
    if conf.chain_id in {56, 97, 137, 80002} or chain_id in {56, 97, 137, 80002}:
        w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    if not w3.is_connected():
        raise BlockchainError(503, "Cannot reach the blockchain RPC")
    return w3


def clear_web3_cache() -> None:
    get_web3.cache_clear()


def vault_contract(w3: Web3 | None = None, conf: VaultSettings | None = None):
    conf = conf or vault_settings()
    if not conf.enabled:
        raise BlockchainError(503, "On-chain vault is not configured")
    client = w3 or get_web3()
    address = client.to_checksum_address(conf.contract_address)
    return client.eth.contract(address=address, abi=conf.abi)


def erc20_contract(w3: Web3 | None = None, conf: VaultSettings | None = None):
    conf = conf or vault_settings()
    client = w3 or get_web3()
    # Minimal ERC-20 ABI for approve / allowance / balance / decimals / symbol.
    abi = [
        {"constant": True, "inputs": [{"name": "owner", "type": "address"}], "name": "balanceOf", "outputs": [{"name": "", "type": "uint256"}], "type": "function"},
        {"constant": True, "inputs": [], "name": "decimals", "outputs": [{"name": "", "type": "uint8"}], "type": "function"},
        {"constant": True, "inputs": [], "name": "symbol", "outputs": [{"name": "", "type": "string"}], "type": "function"},
        {"constant": False, "inputs": [{"name": "spender", "type": "address"}, {"name": "value", "type": "uint256"}], "name": "approve", "outputs": [{"name": "", "type": "bool"}], "type": "function"},
        {"constant": True, "inputs": [{"name": "owner", "type": "address"}, {"name": "spender", "type": "address"}], "name": "allowance", "outputs": [{"name": "", "type": "uint256"}], "type": "function"},
    ]
    return client.eth.contract(address=client.to_checksum_address(conf.token_address), abi=abi)
