from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.blockchain.contract_config import vault_settings
from app.blockchain.web3_client import get_web3, vault_contract
from app.models.blockchain_vault import BlockchainTransaction, VaultSyncState
from app.models.entities import Account

logger = logging.getLogger(__name__)


def _wallet_user(db: Session, wallet: str):
    row = db.scalar(
        select(Account).where(
            Account.connection_method == "blockchain",
            Account.account_number.ilike(wallet),
        ).limit(1)
    )
    if row is None:
        return None, None
    from app.models.entities import AccountGrant

    grant = db.scalar(select(AccountGrant).where(AccountGrant.account_id == row.id).limit(1))
    user_id = grant.user_id if grant is not None else None
    return row.organization_id, user_id


def ingest_receipt_logs(db: Session, receipt) -> int:
    conf = vault_settings()
    if not conf.enabled:
        return 0
    w3 = get_web3()
    vault = vault_contract(w3, conf)
    tip = int(w3.eth.block_number)
    count = 0
    for log in receipt.get("logs") or []:
        if (log.get("address") or "").lower() != conf.contract_address.lower():
            continue
        try:
            event = vault.events.Deposit().process_log(log)
            event_type = "Deposit"
        except Exception:
            try:
                event = vault.events.Withdrawal().process_log(log)
                event_type = "Withdrawal"
            except Exception:
                continue
        args = event["args"]
        wallet = str(args["account"])
        amount = int(args["amount"])
        tx_hash = log["transactionHash"].hex() if hasattr(log["transactionHash"], "hex") else str(log["transactionHash"])
        if not tx_hash.startswith("0x"):
            tx_hash = "0x" + tx_hash
        block_number = int(log["blockNumber"])
        log_index = int(log["logIndex"])
        confs = max(0, tip - block_number + 1)
        status = "confirmed" if receipt.get("status") == 1 and confs >= conf.confirmations else ("failed" if receipt.get("status") == 0 else "pending")
        org_id, user_id = _wallet_user(db, wallet)
        stmt = insert(BlockchainTransaction).values(
            organization_id=org_id,
            user_id=user_id,
            wallet_address=wallet.lower(),
            contract_address=conf.contract_address.lower(),
            token_address=conf.token_address.lower(),
            tx_hash=tx_hash.lower(),
            block_number=block_number,
            log_index=log_index,
            event_type=event_type,
            amount_atomic=amount,
            status=status,
            confirmations=confs,
            raw=json.dumps({"args": {k: (str(v) if not isinstance(v, (str, int, bool)) else v) for k, v in dict(args).items()}}),
            occurred_at=datetime.now(timezone.utc),
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_blockchain_tx_hash_log",
            set_={
                "status": status,
                "confirmations": confs,
                "amount_atomic": amount,
                "updated_at": datetime.now(timezone.utc),
            },
        )
        db.execute(stmt)
        count += 1
    return count


def sync_events(db: Session, *, from_block: int | None = None, to_block: int | None = None) -> dict:
    conf = vault_settings()
    if not conf.enabled:
        return {"synced": 0, "detail": "vault not configured"}
    w3 = get_web3()
    vault = vault_contract(w3, conf)
    tip = int(w3.eth.block_number)
    key = conf.contract_address.lower()
    state = db.get(VaultSyncState, key)
    start = from_block
    if start is None:
        start = int(state.last_block) + 1 if state else max(0, conf.sync_from_block)
    end = tip if to_block is None else min(to_block, tip)
    if end < start:
        return {"synced": 0, "from_block": start, "to_block": end, "tip": tip}

    synced = 0
    # Chunk to avoid RPC limits. Prefer get_logs polling (works without websockets).
    cursor = start
    while cursor <= end:
        chunk_end = min(cursor + 2_000, end)
        events = list(vault.events.Deposit.get_logs(from_block=cursor, to_block=chunk_end)) + list(
            vault.events.Withdrawal.get_logs(from_block=cursor, to_block=chunk_end)
        )
        for event in events:
            wallet = str(event["args"]["account"])
            amount = int(event["args"]["amount"])
            tx_hash = event["transactionHash"].hex() if hasattr(event["transactionHash"], "hex") else str(event["transactionHash"])
            if not tx_hash.startswith("0x"):
                tx_hash = "0x" + tx_hash
            block_number = int(event["blockNumber"])
            log_index = int(event["logIndex"])
            confs = max(0, tip - block_number + 1)
            status = "confirmed" if confs >= conf.confirmations else "pending"
            event_type = event["event"]
            org_id, user_id = _wallet_user(db, wallet)
            stmt = insert(BlockchainTransaction).values(
                organization_id=org_id,
                user_id=user_id,
                wallet_address=wallet.lower(),
                contract_address=conf.contract_address.lower(),
                token_address=conf.token_address.lower(),
                tx_hash=tx_hash.lower(),
                block_number=block_number,
                log_index=log_index,
                event_type=event_type,
                amount_atomic=amount,
                status=status,
                confirmations=confs,
                raw=json.dumps({"event": event_type}),
                occurred_at=datetime.now(timezone.utc),
            )
            stmt = stmt.on_conflict_do_update(
                constraint="uq_blockchain_tx_hash_log",
                set_={
                    "status": status,
                    "confirmations": confs,
                    "updated_at": datetime.now(timezone.utc),
                },
            )
            db.execute(stmt)
            synced += 1
        cursor = chunk_end + 1

    if state is None:
        state = VaultSyncState(contract_address=key, last_block=end)
        db.add(state)
    else:
        state.last_block = max(int(state.last_block or 0), end)
        state.updated_at = datetime.now(timezone.utc)
    db.flush()
    return {"synced": synced, "from_block": start, "to_block": end, "tip": tip}


def refresh_pending_confirmations(db: Session) -> int:
    conf = vault_settings()
    if not conf.enabled:
        return 0
    w3 = get_web3()
    tip = int(w3.eth.block_number)
    rows = list(
        db.scalars(
            select(BlockchainTransaction).where(
                BlockchainTransaction.contract_address == conf.contract_address.lower(),
                BlockchainTransaction.status.in_(["pending", "confirmed"]),
            )
        ).all()
    )
    changed = 0
    for row in rows:
        confs = max(0, tip - int(row.block_number) + 1)
        status = "confirmed" if confs >= conf.confirmations else "pending"
        if row.confirmations != confs or row.status != status:
            row.confirmations = confs
            row.status = status
            changed += 1
    if changed:
        db.flush()
    return changed
