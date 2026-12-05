from __future__ import annotations

from sqlalchemy.orm import Session

from app.blockchain.contract_service import reconcile, user_on_chain
from app.blockchain.transaction_monitor import refresh_pending_confirmations, sync_events


def sync_vault(db: Session) -> dict:
    events = sync_events(db)
    pending = refresh_pending_confirmations(db)
    report = reconcile(db)
    return {"events": events, "pending_updated": pending, "reconcile": report}


def wallet_snapshot(wallet: str) -> dict:
    return user_on_chain(wallet)
