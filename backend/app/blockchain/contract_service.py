from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.blockchain.contract_config import minimum_deposit_atomic, official_token_ok, vault_configured, vault_settings
from app.blockchain.web3_client import BlockchainError, erc20_contract, get_web3, vault_contract
from app.models.blockchain_vault import BlockchainTransaction, VaultSyncState


def _human(amount_atomic: int, decimals: int) -> str:
    scale = Decimal(10) ** decimals
    return format((Decimal(amount_atomic) / scale).quantize(Decimal(10) ** -decimals, rounding=ROUND_DOWN), "f")


def _atomic(amount: Decimal | str | int, decimals: int) -> int:
    value = Decimal(str(amount))
    scale = Decimal(10) ** decimals
    return int((value * scale).to_integral_value(rounding=ROUND_DOWN))


def status_payload() -> dict:
    conf = vault_settings()
    if not conf.enabled:
        return {
            "configured": False,
            "network": conf.network,
            "detail": "Set BLOCKCHAIN_VAULT_ENABLED=true and RPC/contract/token env vars to enable the on-chain vault.",
            "legacy_ledger_active": not conf.replace_legacy,
        }
    if not official_token_ok(conf.chain_id, conf.token_address):
        raise BlockchainError(400, "TOKEN_ADDRESS is not an official stablecoin for this chain id")
    w3 = get_web3()
    vault = vault_contract(w3, conf)
    token = erc20_contract(w3, conf)
    paused = vault.functions.paused().call()
    owner = vault.functions.owner().call()
    contract_balance = int(vault.functions.getContractBalance().call())
    total_deposits = int(vault.functions.getTotalDeposits().call())
    total_withdrawals = int(vault.functions.getTotalWithdrawals().call())
    active = int(vault.functions.activeDepositors().call())
    chain_id = int(w3.eth.chain_id)
    return {
        "configured": True,
        "legacy_ledger_active": False if conf.replace_legacy else True,
        "network": conf.network,
        "chain_id": chain_id,
        "rpc_connected": True,
        "contract_address": conf.contract_address,
        "token_address": conf.token_address,
        "token_symbol": conf.token_symbol,
        "token_decimals": conf.token_decimals,
        "explorer_url": conf.explorer_url,
        "paused": paused,
        "owner": owner,
        "minimum_deposit": conf.minimum_deposit_human,
        "minimum_deposit_atomic": str(minimum_deposit_atomic(conf)),
        "contract_token_balance": _human(contract_balance, conf.token_decimals),
        "contract_token_balance_atomic": str(contract_balance),
        "total_deposits": _human(total_deposits, conf.token_decimals),
        "total_withdrawals": _human(total_withdrawals, conf.token_decimals),
        "active_depositors": active,
        "block_number": int(w3.eth.block_number),
    }


def overview(db: Session) -> dict:
    status = status_payload()
    if not status.get("configured"):
        return status
    conf = vault_settings()
    rows = db.scalars(select(BlockchainTransaction).where(BlockchainTransaction.contract_address == conf.contract_address.lower())).all()
    confirmed = [r for r in rows if r.status == "confirmed"]
    pending = [r for r in rows if r.status == "pending"]
    failed = [r for r in rows if r.status == "failed"]
    sync = db.get(VaultSyncState, conf.contract_address.lower())
    return {
        **status,
        "indexed_transactions": len(rows),
        "verified_transactions": len(confirmed),
        "pending_transactions": len(pending),
        "failed_transactions": len(failed),
        "sync_checkpoint_block": int(sync.last_block) if sync else 0,
        "sync_updated_at": sync.updated_at.isoformat() if sync and sync.updated_at else "",
        "source": "blockchain",
    }


def user_on_chain(wallet: str) -> dict:
    conf = vault_settings()
    if not conf.enabled:
        raise BlockchainError(503, "On-chain vault is not configured")
    w3 = get_web3()
    address = w3.to_checksum_address(wallet)
    vault = vault_contract(w3, conf)
    token = erc20_contract(w3, conf)
    balance = int(vault.functions.getUserBalance(address).call())
    wallet_token = int(token.functions.balanceOf(address).call())
    allowance = int(token.functions.allowance(address, w3.to_checksum_address(conf.contract_address)).call())
    return {
        "wallet_address": address,
        "on_chain_balance": _human(balance, conf.token_decimals),
        "on_chain_balance_atomic": str(balance),
        "wallet_token_balance": _human(wallet_token, conf.token_decimals),
        "allowance": _human(allowance, conf.token_decimals),
        "activated": balance > 0,
        "contract_address": conf.contract_address,
        "token_address": conf.token_address,
        "token_symbol": conf.token_symbol,
        "network": conf.network,
        "chain_id": conf.chain_id,
    }


def list_indexed(
    db: Session,
    *,
    event_type: str | None = None,
    wallet: str | None = None,
    limit: int = 100,
) -> list[dict]:
    conf = vault_settings()
    query = select(BlockchainTransaction).order_by(BlockchainTransaction.block_number.desc(), BlockchainTransaction.log_index.desc())
    if conf.contract_address:
        query = query.where(BlockchainTransaction.contract_address == conf.contract_address.lower())
    if event_type:
        query = query.where(BlockchainTransaction.event_type == event_type)
    if wallet:
        query = query.where(BlockchainTransaction.wallet_address == wallet.lower())
    rows = list(db.scalars(query.limit(max(1, min(limit, 500)))).all())
    return [_tx_view(row, conf.token_decimals, conf.explorer_url) for row in rows]


def _tx_view(row: BlockchainTransaction, decimals: int, explorer: str) -> dict:
    explorer_tx = f"{explorer}/tx/{row.tx_hash}" if explorer and row.tx_hash else ""
    return {
        "id": str(row.id),
        "user_id": str(row.user_id) if row.user_id else "",
        "wallet_address": row.wallet_address,
        "contract_address": row.contract_address,
        "token_address": row.token_address,
        "tx_hash": row.tx_hash,
        "block_number": row.block_number,
        "log_index": row.log_index,
        "event_type": row.event_type,
        "amount": _human(int(row.amount_atomic), decimals),
        "amount_atomic": str(row.amount_atomic),
        "status": row.status,
        "confirmations": row.confirmations,
        "occurred_at": row.occurred_at.isoformat() if row.occurred_at else "",
        "explorer_url": explorer_tx,
    }


def prepare_deposit(wallet: str, amount: Decimal | str) -> dict:
    conf = vault_settings()
    if not conf.enabled:
        raise BlockchainError(503, "On-chain vault is not configured")
    if not official_token_ok(conf.chain_id, conf.token_address):
        raise BlockchainError(400, "TOKEN_ADDRESS is not an official stablecoin for this chain id")
    atomic = _atomic(amount, conf.token_decimals)
    minimum = minimum_deposit_atomic(conf)
    if atomic < minimum:
        raise BlockchainError(400, f"Minimum deposit is {conf.minimum_deposit_human} {conf.token_symbol}")
    w3 = get_web3()
    vault = vault_contract(w3, conf)
    token = erc20_contract(w3, conf)
    account = w3.to_checksum_address(wallet)
    approve_data = token.encode_abi("approve", args=[w3.to_checksum_address(conf.contract_address), atomic])
    deposit_data = vault.encode_abi("deposit", args=[atomic])
    return {
        "network": conf.network,
        "chain_id": conf.chain_id,
        "wallet_address": account,
        "amount": _human(atomic, conf.token_decimals),
        "amount_atomic": str(atomic),
        "minimum_deposit": conf.minimum_deposit_human,
        "steps": [
            {
                "step": 1,
                "action": "approve",
                "to": conf.token_address,
                "data": approve_data,
                "value": "0",
                "description": f"Approve {conf.token_symbol} for the vault",
            },
            {
                "step": 2,
                "action": "deposit",
                "to": conf.contract_address,
                "data": deposit_data,
                "value": "0",
                "description": "Call vault.deposit(amount)",
            },
        ],
        "note": "Sign these transactions in your wallet. Maestro does not hold your private key.",
    }


def prepare_withdraw(wallet: str, amount: Decimal | str) -> dict:
    conf = vault_settings()
    if not conf.enabled:
        raise BlockchainError(503, "On-chain vault is not configured")
    atomic = _atomic(amount, conf.token_decimals)
    if atomic <= 0:
        raise BlockchainError(400, "Enter a withdrawal amount")
    w3 = get_web3()
    vault = vault_contract(w3, conf)
    account = w3.to_checksum_address(wallet)
    balance = int(vault.functions.getUserBalance(account).call())
    if atomic > balance:
        raise BlockchainError(400, "Withdrawal exceeds on-chain vault balance")
    data = vault.encode_abi("withdraw", args=[atomic])
    return {
        "network": conf.network,
        "chain_id": conf.chain_id,
        "wallet_address": account,
        "amount": _human(atomic, conf.token_decimals),
        "amount_atomic": str(atomic),
        "available": _human(balance, conf.token_decimals),
        "steps": [
            {
                "step": 1,
                "action": "withdraw",
                "to": conf.contract_address,
                "data": data,
                "value": "0",
                "description": "Call vault.withdraw(amount)",
            }
        ],
        "note": "Sign this transaction in your wallet. Maestro does not hold your private key.",
    }


def verify_transaction(db: Session, tx_hash: str) -> dict:
    conf = vault_settings()
    if not conf.enabled:
        raise BlockchainError(503, "On-chain vault is not configured")
    w3 = get_web3()
    try:
        receipt = w3.eth.get_transaction_receipt(tx_hash)
    except Exception as exc:
        raise BlockchainError(404, "Transaction not found on the configured RPC") from exc
    tip = int(w3.eth.block_number)
    confs = max(0, tip - int(receipt["blockNumber"]) + 1) if receipt.get("blockNumber") is not None else 0
    status = "confirmed" if receipt.get("status") == 1 and confs >= conf.confirmations else ("failed" if receipt.get("status") == 0 else "pending")
    from app.blockchain.transaction_monitor import ingest_receipt_logs

    ingested = ingest_receipt_logs(db, receipt)
    return {
        "tx_hash": tx_hash,
        "status": status,
        "confirmations": confs,
        "block_number": int(receipt["blockNumber"]) if receipt.get("blockNumber") is not None else 0,
        "ingested_events": ingested,
        "success": receipt.get("status") == 1,
    }


def reconcile(db: Session) -> dict:
    conf = vault_settings()
    status = status_payload()
    if not status.get("configured"):
        return status
    on_chain_balance = int(status["contract_token_balance_atomic"])
    indexed_deposits = db.scalar(
        select(func.coalesce(func.sum(BlockchainTransaction.amount_atomic), 0)).where(
            BlockchainTransaction.contract_address == conf.contract_address.lower(),
            BlockchainTransaction.event_type == "Deposit",
            BlockchainTransaction.status == "confirmed",
        )
    )
    indexed_withdrawals = db.scalar(
        select(func.coalesce(func.sum(BlockchainTransaction.amount_atomic), 0)).where(
            BlockchainTransaction.contract_address == conf.contract_address.lower(),
            BlockchainTransaction.event_type == "Withdrawal",
            BlockchainTransaction.status == "confirmed",
        )
    )
    indexed_net = int(indexed_deposits or 0) - int(indexed_withdrawals or 0)
    return {
        **status,
        "indexed_net_atomic": str(indexed_net),
        "indexed_net": _human(indexed_net, conf.token_decimals),
        "reconciled": indexed_net == on_chain_balance,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def legacy_disabled() -> bool:
    conf = vault_settings()
    return conf.enabled and conf.replace_legacy
