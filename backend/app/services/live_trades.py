from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from datetime import datetime, timezone
from decimal import Decimal

from app.connectors.registry import connector_for
from app.models.entities import Account, AccountConnection, DrawdownSnapshot, EquitySnapshot, Position, User
from tradeguard_risk.drawdown import current_drawdown_pct
from app.services.account_service import load_credentials, visible_account_query
from app.services.ingest_service import _state, _trading_date, _upsert_position


_sync_errors: dict[str, str] = {}


def terminal_accounts(db: Session) -> list[Account]:
    accounts = db.scalars(select(Account).where(Account.connection_method.in_(["metaapi", "passprop", "local_mt5", "pocketoption"]))).all()
    live: list[Account] = []
    for account in accounts:
        if account.status in {"disconnected", "deleted"}:
            continue
        link = db.scalar(select(AccountConnection).where(AccountConnection.account_id == account.id))
        if link is None or link.last_success_at is None or link.status == "disconnected":
            continue
        live.append(account)
    return live


_history_at: dict[str, float] = {}


def refresh_live_books(db: Session) -> None:
    accounts = terminal_accounts(db)
    refresh_open_trades(db, accounts)
    _sync_histories(db, accounts)
    from app.services.naked_limits import remind_naked_limits
    from app.services.setup_watch import watch_setups
    from app.services.trade_watch import watch_open_trades

    watch_open_trades(db, accounts)
    watch_setups(db, accounts)
    remind_naked_limits(db)
    from app.services.event_push_service import announce_app_update

    announce_app_update(db)


def _sync_histories(db: Session, accounts: list[Account]) -> None:
    import time

    from app.services.journal_service import _sync_terminal_history

    now = time.monotonic()
    for account in accounts:
        key = str(account.id)
        if now - _history_at.get(key, 0) < 900:
            continue
        _history_at[key] = now
        _sync_terminal_history(db, account)


def current_sync_errors(accounts: list[Account]) -> list[dict]:
    errors: list[dict] = []
    for account in accounts:
        detail = _sync_errors.get(str(account.id))
        if detail:
            errors.append({"account_id": str(account.id), "account": account.display_name, "detail": detail})
    return errors


def connected_accounts(db: Session, user: User, roles: list[str]) -> list[Account]:
    accounts = db.scalars(visible_account_query(db, user, roles)).all()
    connected: list[Account] = []
    for account in accounts:
        link = db.scalar(select(AccountConnection).where(AccountConnection.account_id == account.id))
        if account.connection_method in {"metaapi", "passprop", "local_mt5", "pocketoption"} and link is not None and link.last_success_at is not None:
            connected.append(account)
            continue
        if account.status == "connected" or (link is not None and link.status == "connected"):
            connected.append(account)
    return connected


def refresh_open_trades(db: Session, accounts: list[Account], force: bool = False) -> list[dict]:
    """Pull the open book from each terminal that can answer. A failed pull leaves the stored book unchanged."""
    errors: list[dict] = []
    for account in accounts:
        if account.connection_method in {"webhook", "blockchain", "mining"}:
            continue
        error = refresh_terminal(db, account, force=force)
        if error:
            errors.append(error)
    return errors


_pocket_at: dict[str, float] = {}
_pocket_paused: set[str] = set()
_meta_at: dict[str, float] = {}
_META_REFRESH_SECONDS = 1.0


def clear_pocket_throttle(account_id) -> None:
    key = str(account_id)
    _pocket_at.pop(key, None)
    _pocket_paused.discard(key)


def pause_pocket_refresh(account_id) -> None:
    _pocket_paused.add(str(account_id))


def clear_meta_throttle(account_id=None) -> None:
    if account_id is None:
        _meta_at.clear()
        return
    _meta_at.pop(str(account_id), None)


def _refresh_blocked(db: Session | None, account: Account) -> bool:
    if str(account.id) in _pocket_paused:
        return True
    if account.status in {"disconnected", "deleted"}:
        return True
    if db is None:
        return False
    status = db.scalar(select(Account.status).where(Account.id == account.id))
    return status is None or status in {"disconnected", "deleted"}


def refresh_terminal(db: Session, account: Account, force: bool = False) -> dict | None:
    """Read open trades and account equity from one terminal. A failed read leaves the stored book unchanged."""
    if account.connection_method in {"webhook", "blockchain", "mining", "flash_yield"}:
        return None
    if _refresh_blocked(db, account):
        return None
    key = str(account.id)
    if account.connection_method in {"metaapi", "passprop"}:
        import time

        now = time.monotonic()
        if now - _meta_at.get(key, 0) < _META_REFRESH_SECONDS:
            return None
        _meta_at[key] = now
    if account.connection_method == "pocketoption":
        import time

        now = time.monotonic()
        if now - _pocket_at.get(key, 0) < 15:
            return None
        _pocket_at[key] = now
    connector = connector_for(account.connection_method)
    fetch = getattr(connector, "fetch_positions", None) if connector is not None else None
    if fetch is None:
        return None
    credentials: dict = {}
    try:
        credentials = load_credentials(db, account.id)
        if account.connection_method == "pocketoption":
            from app.connectors.options_platforms import is_pocket_live

            if not is_pocket_live(credentials):
                return None
        positions = fetch(credentials)
        positions_error = None
    except Exception as exc:  # noqa: BLE001
        positions = None
        positions_error = _safe_detail(exc)
        if account.connection_method not in {"metaapi", "passprop"}:
            _sync_errors[key] = positions_error
            return {"account_id": key, "account": account.display_name, "detail": positions_error}
    if _refresh_blocked(db, account):
        return None
    fetch_account = getattr(connector, "fetch_account", None)
    info = None
    account_error = None
    if fetch_account is not None:
        try:
            info = fetch_account(credentials)
        except Exception as exc:  # noqa: BLE001
            account_error = _safe_detail(exc)
    if account.connection_method in {"metaapi", "passprop"}:
        from app.services.metaapi_recover import recover_metaapi_book

        positions, info, _recovered = recover_metaapi_book(connector, credentials, positions, info, force=force)
    if positions is None:
        detail = positions_error or "The terminal did not return open trades"
        _sync_errors[key] = detail
        return {"account_id": key, "account": account.display_name, "detail": detail}
    _sync_errors.pop(key, None)
    if account.connection_method in {"metaapi", "passprop"}:
        from app.services.metaapi_recover import price_positions

        positions = price_positions(connector, credentials, positions)
    _replace_open_book(db, account, positions)
    if fetch_account is not None:
        if info is None:
            detail = account_error or "MetaAPI did not return account information"
            _sync_errors[key] = detail
            return {"account_id": key, "account": account.display_name, "detail": detail}
        if not _refresh_blocked(db, account):
            blocked = _reject_unconfirmed_zero(db, account, credentials, info)
            if blocked:
                _sync_errors[key] = blocked
                return {"account_id": key, "account": account.display_name, "detail": blocked}
            if positions:
                floating = sum((Decimal(row.profit or 0) for row in positions), Decimal("0"))
                if snapshot_equity_needs_mark(info, floating):
                    info.equity = (info.balance or Decimal("0")) + floating
                    info.free_margin = info.equity - (info.margin or Decimal("0"))
            _apply_live_state(db, account, info)
            if account.connection_method == "pocketoption":
                _remember_pocket_live(db, account, credentials, info)
    if _refresh_blocked(db, account):
        return None
    _mark_terminal_alive(db, account)
    account.last_sync_at = datetime.now(timezone.utc)
    return None


def snapshot_equity_needs_mark(info, floating: Decimal) -> bool:
    if info is None:
        return False
    equity = Decimal(info.equity or 0)
    balance = Decimal(info.balance or 0)
    if floating == 0:
        return False
    return equity == balance or equity == 0


def mark_live_book(db: Session, accounts: list[Account]) -> None:
    """Reprice stored open trades from live quotes so PnL keeps moving between full book reads."""
    from app.connectors.types import NormalizedPosition
    from app.services.metaapi_recover import price_positions

    for account in accounts:
        if account.connection_method not in {"metaapi", "passprop"}:
            continue
        rows = db.scalars(select(Position).where(Position.account_id == account.id, Position.status == "open")).all()
        if not rows:
            continue
        try:
            credentials = load_credentials(db, account.id)
        except Exception:
            continue
        connector = connector_for(account.connection_method)
        if connector is None:
            continue
        live = [
            NormalizedPosition(
                account_id=str(account.id),
                ticket=row.ticket,
                symbol=row.symbol,
                side=row.side,
                volume=Decimal(row.volume or 0),
                entry_price=Decimal(row.entry_price or 0),
                current_price=Decimal(row.current_price or 0),
                stop_loss=row.stop_loss,
                take_profit=row.take_profit,
                profit=Decimal(row.profit or 0),
                swap=Decimal(row.swap or 0),
                commission=Decimal(row.commission or 0),
                open_time=row.open_time,
                magic_number=row.magic_number,
                comment=row.comment or "",
            )
            for row in rows
        ]
        priced = price_positions(connector, credentials, live)
        by_ticket = {row.ticket: row for row in priced}
        floating = Decimal("0")
        for row in rows:
            found = by_ticket.get(row.ticket)
            if found is None:
                floating += Decimal(row.profit or 0)
                continue
            row.current_price = found.current_price
            row.profit = found.profit
            floating += Decimal(found.profit or 0)
        state = _state(db, account)
        if state.balance is not None:
            state.equity = Decimal(state.balance or 0) + floating
            state.free_margin = state.equity - Decimal(state.margin or 0)
            state.as_of = datetime.now(timezone.utc)
            state.stale = False
    db.flush()


def _reject_unconfirmed_zero(db: Session, account: Account, credentials: dict, info) -> str:
    """Keep the last known balance when MetaAPI reports 0 while the broker link is not confirmed."""
    incoming_zero = (info.balance or 0) == 0 and (info.equity or 0) == 0
    if not incoming_zero or account.connection_method not in {"metaapi", "passprop"}:
        return ""
    state = _state(db, account)
    previous = max(state.balance or 0, state.equity or 0)
    if previous <= 0:
        from app.services.metaapi_recover import balance_from_deals

        recovered = balance_from_deals(_recent_deals(db, account, days=7))
        if recovered is not None and recovered > 0:
            info.balance = recovered
            info.equity = recovered
            return ""
        return ""
    from app.connectors.metaapi import MetaApiConnector

    snapshot = MetaApiConnector().connection_snapshot(credentials)
    found = snapshot.get("account") if isinstance(snapshot, dict) else None
    if snapshot.get("ok") and isinstance(found, dict):
        live_balance = found.get("balance")
        live_equity = found.get("equity")
        try:
            confirmed = max(Decimal(str(live_balance or 0)), Decimal(str(live_equity or 0)))
        except Exception:
            confirmed = Decimal("0")
        if confirmed > 0:
            info.balance = Decimal(str(live_balance or confirmed))
            info.equity = Decimal(str(live_equity or confirmed))
            return ""
        return ""
    detail = str(snapshot.get("detail") or "MetaAPI could not confirm the broker balance")
    return detail


def _remember_pocket_live(db: Session, account: Account, credentials: dict, info) -> None:
    from app.core.encryption import encrypt_json
    from app.models.entities import AccountCredential

    mode = str(credentials.get("active_mode") or account.server or "").strip().lower()
    if mode not in {"demo", "real"}:
        mode = "real"
    creds = dict(credentials)
    creds["active_mode"] = mode
    creds[f"{mode}_balance"] = f"{info.balance:.2f}"
    creds[f"{mode}_currency"] = str(info.currency or creds.get(f"{mode}_currency") or "USD")
    nonce, ciphertext = encrypt_json(creds)
    row = db.scalar(select(AccountCredential).where(AccountCredential.account_id == account.id))
    if row is None:
        db.add(AccountCredential(account_id=account.id, nonce=nonce, ciphertext=ciphertext))
        return
    row.nonce = nonce
    row.ciphertext = ciphertext
    row.rotated_at = datetime.now(timezone.utc)


def _apply_live_state(db: Session, account: Account, info) -> None:
    state = _state(db, account)
    now = datetime.now(timezone.utc)
    today = _trading_date(account, now)
    if state.trading_date != today:
        state.day_start_equity = info.equity
        state.trading_date = today
    if state.peak_equity is None or info.equity > state.peak_equity:
        state.peak_equity = info.equity
    state.balance = info.balance
    state.equity = info.equity
    state.margin = info.margin
    state.free_margin = info.free_margin
    state.margin_level = info.margin_level
    state.as_of = now
    state.stale = False
    _record_equity_point(db, account, state, now)


def _record_equity_point(db: Session, account: Account, state, now: datetime) -> None:
    latest = db.scalar(
        select(EquitySnapshot.captured_at).where(EquitySnapshot.account_id == account.id).order_by(EquitySnapshot.captured_at.desc()).limit(1)
    )
    if latest is not None and (now - latest).total_seconds() < 60:
        return
    equity = state.equity or 0
    balance = state.balance or 0
    db.add(EquitySnapshot(account_id=account.id, captured_at=now, equity=equity, balance=balance))
    peak = state.peak_equity or equity
    db.add(
        DrawdownSnapshot(
            account_id=account.id,
            captured_at=now,
            equity=equity,
            peak_equity=peak,
            drawdown_abs=max(peak - equity, 0),
            drawdown_pct=current_drawdown_pct(peak, equity),
        )
    )


def _mark_terminal_alive(db: Session, account: Account) -> None:
    now = datetime.now(timezone.utc)
    account.status = "connected"
    link = db.scalar(select(AccountConnection).where(AccountConnection.account_id == account.id))
    if link is None:
        return
    link.status = "connected"
    link.last_heartbeat_at = now
    link.last_success_at = now
    link.last_error_code = ""


def _replace_open_book(db: Session, account: Account, positions: list) -> None:
    live = {str(position.ticket) for position in positions}
    stored = db.scalars(select(Position).where(Position.account_id == account.id, Position.status == "open")).all()
    closed = [row for row in stored if row.ticket not in live]
    deals = _recent_deals(db, account) if closed else []
    for row in closed:
        row.status = "closed"
        from app.services.event_push_service import announce_closed_level

        announce_closed_level(db, account, row, deals=deals)
    for position in positions:
        _upsert_position(db, account, position)
    db.flush()


def _recent_deals(db: Session, account: Account, days: int = 2) -> list:
    if account.connection_method not in {"metaapi", "passprop"}:
        return []
    connector = connector_for(account.connection_method)
    fetch = getattr(connector, "fetch_deals", None)
    if fetch is None:
        return []
    from datetime import timedelta

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    try:
        rows = fetch(load_credentials(db, account.id), start, end)
    except Exception:
        return []
    return [row for row in rows if isinstance(row, dict)]


def _safe_detail(exc: Exception) -> str:
    text = str(exc).strip()
    lowered = text.lower()
    if "circuit open" in lowered:
        return "MetaAPI is busy. Retrying shortly."
    if "billing or access" in lowered or "cannot find this trading account" in lowered:
        return text[:180]
    if not text or any(word in lowered for word in ("token", "password", "auth-token", "api_key")):
        return "The terminal did not return open trades"
    return text[:180]
