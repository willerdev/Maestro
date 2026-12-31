from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.app_update import download_apk, download_page, router as app_update_router

from app.api.v1.platform import metrics as metrics_endpoint
from app.api.v1.platform import ready as ready_endpoint
from app.api.v1.payments import router as payments_router
from app.api.v1.portal import router as portal_router
from app.api.v1.assets import router as assets_router
from app.api.v1.funds import router as funds_router
from app.api.v1.journal import router as journal_router
from app.api.v1.recovery import router as recovery_router
from app.api.v1.platform import router as platform_router
from app.api.v1.router import router
from app.api.v1.pocketoption import router as pocketoption_router
from app.api.v1.chain import router as chain_router
from app.api.v1.extra_wallets import router as extra_wallets_router
from app.api.v1.contracts import router as contracts_router
from app.api.v1.mobile import router as mobile_router
from app.api.v1.flash_yield import router as flash_yield_router
from app.api.v1.notify import router as notify_router
from app.api.v1.investor_desk import router as investor_desk_router
from app.api.v1.privacy import router as privacy_router
from app.api.v1.broadcast import router as broadcast_router
from app.api.v1.rewards import router as rewards_router
from app.api.v1.admin_users import router as admin_users_router
from app.api.v1.admin_push import router as admin_push_router
from app.api.v1.setup_routes import router as setup_router
from app.core.telemetry import RequestTimer, telemetry
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.core.redaction import configure_logging
from app.services.auth_service import ensure_rbac
from app.services.ingest_service import sweep_heartbeats
from app.services.seed import seed_admin, seed_sample

logger = logging.getLogger(__name__)
_MOBILE = Path(__file__).resolve().parent / "mobile"


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    if settings.environment == "production":
        if settings.jwt_secret in {"change-me", "replace-with-a-long-random-string"}:
            raise RuntimeError("Set JWT_SECRET to a long random value before running production")
        if not settings.master_key or settings.master_key == settings.local_dev_master_key:
            raise RuntimeError("Set a unique MASTER_KEY before running production")
    app = FastAPI(title="Maestro", version="0.1.0", docs_url="/docs", redoc_url="/redoc")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router, prefix="/api/v1")
    app.include_router(setup_router, prefix="/api/v1")
    app.include_router(pocketoption_router, prefix="/api/v1")
    app.include_router(platform_router, prefix="/api/v1")
    app.include_router(payments_router, prefix="/api/v1")
    app.include_router(recovery_router, prefix="/api/v1")
    app.include_router(journal_router, prefix="/api/v1")
    app.include_router(funds_router, prefix="/api/v1")
    app.include_router(assets_router, prefix="/api/v1")
    app.include_router(portal_router, prefix="/api/v1")
    app.include_router(chain_router, prefix="/api/v1")
    app.include_router(extra_wallets_router, prefix="/api/v1")
    app.include_router(rewards_router, prefix="/api/v1")
    app.include_router(contracts_router, prefix="/api/v1")
    app.include_router(mobile_router, prefix="/api/v1")
    app.include_router(flash_yield_router, prefix="/api/v1")
    app.include_router(notify_router, prefix="/api/v1")
    app.include_router(investor_desk_router, prefix="/api/v1")
    app.include_router(privacy_router, prefix="/api/v1")
    app.include_router(broadcast_router, prefix="/api/v1")
    app.include_router(admin_users_router, prefix="/api/v1")
    app.include_router(admin_push_router, prefix="/api/v1")
    app.include_router(app_update_router, prefix="/api/v1")
    from app.api.v1.peer_transfers import router as peer_transfer_router
    from app.api.v1.support import router as support_router

    app.include_router(peer_transfer_router, prefix="/api/v1")
    app.include_router(support_router, prefix="/api/v1")
    app.mount("/m", StaticFiles(directory=str(_MOBILE), html=True), name="mobile")

    @app.get("/download/maestro.apk")
    def serve_apk():
        return download_apk()

    @app.get("/download")
    def serve_download(request: Request):
        return download_page(request)

    @app.middleware("http")
    async def observe_request(request, call_next):
        timer = RequestTimer()
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        telemetry.observe(request.url.path, response.status_code, timer.elapsed_ms())
        logging.getLogger("tradeguard.http").info(
            "http_request method=%s path=%s status=%s duration_ms=%.1f",
            request.method,
            request.url.path,
            response.status_code,
            timer.elapsed_ms(),
        )
        return response

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception):
        logger.exception("unhandled_request_error path=%s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "The desk hit a temporary error. Wait a moment and try again."},
        )

    @app.get("/health")
    def root_health() -> dict:
        return {"status": "ok", "service": "maestro", "mode": "phone" if settings.lightweight else "desk"}

    if settings.lightweight:
        @app.get("/")
        def phone_home():
            return RedirectResponse("/m/")

    @app.get("/ready")
    def root_ready(db=Depends(get_db)):
        return ready_endpoint(db)

    @app.get("/metrics")
    def root_metrics(request: Request, db=Depends(get_db)):
        return metrics_endpoint(request, db)

    @app.on_event("startup")
    def startup() -> None:
        if settings.environment == "test":
            return
        db = SessionLocal()
        try:
            ensure_rbac(db)
            seed_admin(db)
            if settings.seed_sample_data:
                seed_sample(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("startup_seed_failed")
        try:
            from app.services.license_service import ensure_pool

            ensure_pool(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("license_pool_failed")
        finally:
            db.close()
        if settings.environment != "test" and not settings.lightweight:
            try:
                from app.services.chain_service import resume_capped_miners

                boot = SessionLocal()
                try:
                    resume_capped_miners(boot)
                finally:
                    boot.close()
            except Exception:
                logger.exception("capped_miner_resume_failed")
            threading.Thread(target=_heartbeat_loop, name="heartbeat-sweep", daemon=True).start()
            threading.Thread(target=_live_book_loop, name="live-book", daemon=True).start()
            threading.Thread(target=_telegram_trade_loop, name="telegram-trades", daemon=True).start()
            threading.Thread(target=_telegram_copy_loop, name="telegram-copy", daemon=True).start()
            threading.Thread(target=_contract_yield_loop, name="contract-yield", daemon=True).start()
            threading.Thread(target=_operating_fee_loop, name="operating-fees", daemon=True).start()
            threading.Thread(target=_mining_accrual_loop, name="mining-accrual", daemon=True).start()
        if settings.environment != "test":
            # Phone hosts skip the desk live-book loop, so closed-app notices run here too.
            threading.Thread(target=_event_notice_loop, name="event-notices", daemon=True).start()
            # Flash Yield ticks (maturity, weekend hold, hourly WhatsApp) must run on phone API hosts too.
            threading.Thread(target=_flash_yield_loop, name="flash-yield", daemon=True).start()
            # Does nothing until an administrator switches Rewards on. A database lock keeps it to one host.
            threading.Thread(target=_rewards_loop, name="rewards", daemon=True).start()
            threading.Thread(target=_peer_transfer_loop, name="peer-transfers", daemon=True).start()
            threading.Thread(target=_pocket_bot_loop, name="pocket-bot", daemon=True).start()

    return app


def _live_book_loop() -> None:
    """Keep open prices in the database so the desk can read them without waiting on the broker."""
    from app.services.live_trades import refresh_live_books

    while True:
        started = time.monotonic()
        db = SessionLocal()
        try:
            refresh_live_books(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("live_book_failed")
        finally:
            db.close()
        time.sleep(max(0.0, 2.0 - (time.monotonic() - started)))


def _telegram_trade_loop() -> None:
    from app.services.alert_service import drain_telegram_trades

    while True:
        db = SessionLocal()
        try:
            drain_telegram_trades(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("telegram_trade_failed")
        finally:
            db.close()
        time.sleep(2)


def _telegram_copy_loop() -> None:
    from app.services.telegram_user import drain_copied_signals

    while True:
        db = SessionLocal()
        try:
            drain_copied_signals(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("telegram_copy_failed")
        finally:
            db.close()
        time.sleep(2)


def _heartbeat_loop() -> None:
    while True:
        time.sleep(15)
        db = SessionLocal()
        try:
            sweep_heartbeats(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("heartbeat_sweep_failed")
        finally:
            db.close()


def _contract_yield_loop() -> None:
    from app.services.contract_service import accrue_all

    while True:
        db = SessionLocal()
        try:
            accrue_all(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("contract_yield_failed")
        finally:
            db.close()
        time.sleep(3600)


def _operating_fee_loop() -> None:
    from app.services.expense_service import tick_operating_fees

    while True:
        db = SessionLocal()
        try:
            tick_operating_fees(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("operating_fees_failed")
        finally:
            db.close()
        time.sleep(60)


def _mining_accrual_loop() -> None:
    from app.services.mining_plan_service import tick_all_accruals

    while True:
        db = SessionLocal()
        try:
            tick_all_accruals(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("mining_accrual_failed")
        finally:
            db.close()
        time.sleep(60)


def _event_notice_loop() -> None:
    from app.services.event_push_service import tick_closed_app_notices

    while True:
        db = SessionLocal()
        try:
            tick_closed_app_notices(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("event_notice_failed")
        finally:
            db.close()
        time.sleep(30)


def _flash_yield_loop() -> None:
    from app.services.flash_yield_service import tick_all

    while True:
        db = SessionLocal()
        try:
            tick_all(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("flash_yield_failed")
        finally:
            db.close()
        # Keep path ticks fresh for the desk poll without putting WhatsApp on the request path.
        time.sleep(5)


def _pocket_bot_loop() -> None:
    from app.services.pocket_bot_service import tick_all

    while True:
        db = SessionLocal()
        try:
            tick_all(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("pocket_bot_failed")
        finally:
            db.close()
        time.sleep(5)


def _peer_transfer_loop() -> None:
    from app.services.peer_transfer_service import settle_due

    while True:
        db = SessionLocal()
        try:
            settle_due(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("peer_transfer_failed")
        finally:
            db.close()
        time.sleep(20)


def _rewards_loop() -> None:
    from app.services.rewards.engine import tick

    while True:
        db = SessionLocal()
        try:
            tick(db)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("rewards_failed")
        finally:
            db.close()
        time.sleep(60)


app = create_app()
