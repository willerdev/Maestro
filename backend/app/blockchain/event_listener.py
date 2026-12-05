from __future__ import annotations

import logging
import threading
import time

from app.core.database import SessionLocal

logger = logging.getLogger(__name__)
_started = False


def start_vault_monitor(*, interval_seconds: int = 30) -> None:
    global _started
    if _started:
        return
    _started = True

    def _loop() -> None:
        from app.blockchain.balance_sync import sync_vault
        from app.blockchain.contract_config import vault_configured

        while True:
            if vault_configured():
                db = SessionLocal()
                try:
                    result = sync_vault(db)
                    db.commit()
                    logger.info("vault_sync %s", result.get("events"))
                except Exception:
                    db.rollback()
                    logger.exception("vault_sync_failed")
                finally:
                    db.close()
            time.sleep(interval_seconds)

    threading.Thread(target=_loop, name="vault-monitor", daemon=True).start()
