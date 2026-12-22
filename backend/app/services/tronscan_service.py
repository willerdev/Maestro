"""Look up TRON transfers on Tronscan for deposit confirmation."""

from __future__ import annotations

import logging
import re

import httpx

logger = logging.getLogger(__name__)

_TX_HASH = re.compile(r"^[a-fA-F0-9]{64}$")
_TRONSCAN_INFO = "https://apilist.tronscanapi.com/api/transaction-info"
_TRONSCAN_FALLBACK = "https://apilist.tronscan.org/api/transaction-info"


class TronscanError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def normalize_tx_hash(raw: str) -> str:
    value = str(raw or "").strip()
    if value.startswith("0x"):
        value = value[2:]
    if not _TX_HASH.fullmatch(value):
        raise TronscanError(400, "Paste a 64-character TRON transaction hash")
    return value.lower()


def tronscan_tx_url(tx_hash: str) -> str:
    return f"https://tronscan.org/#/transaction/{normalize_tx_hash(tx_hash)}"


def tronscan_address_url(address: str) -> str:
    cleaned = str(address or "").strip()
    return f"https://tronscan.org/#/address/{cleaned}" if cleaned else "https://tronscan.org/"


def lookup_transaction(tx_hash: str, *, client: httpx.Client | None = None) -> dict:
    digest = normalize_tx_hash(tx_hash)
    own = client is None
    http = client or httpx.Client(timeout=20)
    try:
        data = _fetch(http, digest)
    finally:
        if own:
            http.close()
    if not data:
        raise TronscanError(404, "That transaction was not found on Tronscan yet")
    confirmed = bool(data.get("confirmed")) or str(data.get("contractRet") or "").upper() == "SUCCESS"
    to_address = str(data.get("toAddress") or data.get("to_address") or "").strip()
    from_address = str(data.get("ownerAddress") or data.get("from_address") or "").strip()
    amount = _amount(data)
    token = str(data.get("tokenInfo", {}).get("tokenAbbr") or data.get("token_abbr") or data.get("contract_type") or "TRX")
    if isinstance(data.get("trc20TransferInfo"), list) and data["trc20TransferInfo"]:
        transfer = data["trc20TransferInfo"][0] or {}
        to_address = str(transfer.get("to_address") or to_address).strip()
        from_address = str(transfer.get("from_address") or from_address).strip()
        amount = str(transfer.get("amount_str") or transfer.get("quant") or amount)
        token = str(transfer.get("symbol") or token or "USDT")
        decimals = int(transfer.get("decimals") or 6)
        amount = _scale_amount(amount, decimals)
    return {
        "tx_hash": digest,
        "confirmed": confirmed,
        "contract_ret": str(data.get("contractRet") or ""),
        "to_address": to_address,
        "from_address": from_address,
        "amount": amount,
        "token": token.upper() if token else "USDT",
        "tronscan_url": tronscan_tx_url(digest),
        "block": data.get("block") or data.get("blockNumber") or "",
        "timestamp": data.get("timestamp") or data.get("date_created") or "",
    }


def _fetch(client: httpx.Client, digest: str) -> dict:
    for url in (_TRONSCAN_INFO, _TRONSCAN_FALLBACK):
        try:
            response = client.get(url, params={"hash": digest}, headers={"User-Agent": "Maestro"})
        except httpx.HTTPError:
            logger.warning("tronscan_unreachable url=%s", url, exc_info=True)
            continue
        if response.status_code >= 400:
            continue
        try:
            data = response.json()
        except ValueError:
            continue
        if isinstance(data, dict) and (data.get("hash") or data.get("contractRet") or data.get("toAddress")):
            return data
    return {}


def _amount(data: dict) -> str:
    for key in ("amount", "quant", "value"):
        if data.get(key) is not None:
            return str(data.get(key))
    return ""


def _scale_amount(raw: str, decimals: int) -> str:
    digits = re.sub(r"[^0-9]", "", str(raw or ""))
    if not digits:
        return str(raw or "")
    if decimals <= 0:
        return digits
    if len(digits) <= decimals:
        whole = "0"
        frac = digits.zfill(decimals)
    else:
        whole = digits[:-decimals].lstrip("0") or "0"
        frac = digits[-decimals:]
    frac = frac.rstrip("0")
    return whole if not frac else f"{whole}.{frac}"
