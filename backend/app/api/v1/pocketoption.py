from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core.database import get_db
from app.connectors.options_platforms import public_platforms
from app.models.entities import Account
from app.services.account_service import AccountError, get_visible_account, load_credentials, save_credentials, set_pocket_mode
from app.services.pocket_browser import PocketLoginError, close_login, login_status, open_login
from app.services.pocket_phone import phone_credentials, phone_snapshot

router = APIRouter()


class PocketModeIn(BaseModel):
    mode: str


class PocketLoginIn(BaseModel):
    mode: str = "real"
    platform: str = "pocketoption"


class PocketSessionIn(BaseModel):
    mode: str = "real"
    platform: str = "pocketoption"
    frames: list[str] = []


class PocketBotIn(BaseModel):
    asset: str = "EURUSD"
    ma_period: int = 20
    expiry_seconds: int = 60
    base_stake: str = "1"
    recovery: str = "off"
    multiplier: str = "2"
    gale_limit: int = 3


@router.get("/connections/options/platforms")
def list_options_platforms(principal: Principal = Depends(get_principal)):
    principal.require("accounts.connect")
    return {"platforms": public_platforms()}


@router.post("/connections/pocketoption/login")
def start_pocket_login(payload: PocketLoginIn, principal: Principal = Depends(get_principal)):
    principal.require("accounts.connect")
    mode = str(payload.mode or "").strip().lower()
    if mode not in {"demo", "real"}:
        raise HTTPException(400, "Choose Demo or Real")
    try:
        session = open_login(str(principal.user.id), mode, payload.platform)
    except PocketLoginError as exc:
        raise HTTPException(400, exc.detail) from exc
    return session.snapshot()


@router.get("/connections/pocketoption/login/{session_id}")
def pocket_login_status(session_id: str, principal: Principal = Depends(get_principal)):
    principal.require("accounts.connect")
    try:
        return login_status(session_id, str(principal.user.id)).snapshot()
    except PocketLoginError as exc:
        raise HTTPException(404, exc.detail) from exc


@router.delete("/connections/pocketoption/login/{session_id}")
def stop_pocket_login(session_id: str, principal: Principal = Depends(get_principal)):
    principal.require("accounts.connect")
    try:
        close_login(session_id, str(principal.user.id))
    except PocketLoginError as exc:
        raise HTTPException(404, exc.detail) from exc
    return {"closed": True}


@router.post("/connections/pocketoption/session")
def capture_pocket_session(payload: PocketSessionIn, principal: Principal = Depends(get_principal)):
    principal.require("accounts.connect")
    mode = str(payload.mode or "").strip().lower()
    if mode not in {"demo", "real"}:
        raise HTTPException(400, "Choose Demo or Real")
    try:
        credentials = phone_credentials(
            {
                "mode": mode,
                "platform": payload.platform,
                "frames": payload.frames,
            }
        )
    except PocketLoginError as exc:
        raise HTTPException(400, exc.detail) from exc
    return phone_snapshot(credentials)


@router.post("/accounts/{account_id}/pocketoption/session")
def replace_pocket_session(
    account_id: UUID,
    payload: PocketSessionIn,
    request: Request,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    from app.api.v1.router import _account_payload, _client_ip
    from app.domain.audit import write_audit
    from app.services.live_trades import clear_pocket_throttle, refresh_terminal

    principal.require("accounts.connect")
    account = get_visible_account(db, principal.user, principal.roles, account_id)
    if account.connection_method != "pocketoption":
        raise HTTPException(400, "This is not a Pocket Option account")
    mode = str(payload.mode or "").strip().lower()
    if mode not in {"demo", "real"}:
        raise HTTPException(400, "Choose Demo or Real")
    try:
        credentials = phone_credentials({"mode": mode, "platform": payload.platform, "frames": payload.frames})
    except PocketLoginError as exc:
        raise HTTPException(400, exc.detail) from exc
    previous = load_credentials(db, account.id)
    previous_uid = str(previous.get("uid") or account.account_number or "").strip()
    if previous_uid and credentials.get("uid") and previous_uid != str(credentials.get("uid")):
        raise HTTPException(400, "Sign in to the same Pocket Option account")
    save_credentials(db, account.id, credentials)
    account.server = mode
    account.account_number = str(credentials.get("uid") or account.account_number)
    account.status = "connected"
    write_audit(
        db,
        organization_id=principal.user.organization_id,
        actor_user_id=principal.user.id,
        action="pocket_session_replaced",
        entity_type="account",
        entity_id=str(account.id),
        after={"mode": mode, "uid": credentials.get("uid")},
        ip_address=_client_ip(request),
    )
    clear_pocket_throttle(account.id)
    refresh_terminal(db, account)
    db.commit()
    return _account_payload(db, account)


@router.post("/accounts/{account_id}/pocketoption/mode")
def set_mode(account_id: UUID, payload: PocketModeIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from app.api.v1.router import _account_payload, _client_ip

    principal.require("accounts.connect")
    account = get_visible_account(db, principal.user, principal.roles, account_id)
    try:
        account = set_pocket_mode(db, principal.user, account, payload.mode, _client_ip(request))
        db.commit()
    except AccountError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    body = _account_payload(db, account)
    from app.models.entities import Position
    from sqlalchemy import select

    rows = db.scalars(select(Position).where(Position.account_id == account.id, Position.status == "open")).all()
    from app.api.v1.router import _position_payload

    body["positions"] = [_position_payload(row) for row in rows]
    return body


def _pocket_account(db: Session, principal: Principal, account_id: UUID) -> Account:
    account = get_visible_account(db, principal.user, principal.roles, account_id)
    if account.connection_method != "pocketoption":
        raise HTTPException(400, "This is not a Pocket Option account")
    return account


@router.get("/accounts/{account_id}/pocketoption/bot")
def get_pocket_bot(account_id: UUID, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from app.services.pocket_bot_service import bot_payload, get_bot

    principal.require("accounts.read")
    account = _pocket_account(db, principal, account_id)
    return bot_payload(get_bot(db, account), account)


@router.post("/accounts/{account_id}/pocketoption/bot")
def save_pocket_bot(account_id: UUID, payload: PocketBotIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from app.services.pocket_bot_service import PocketBotError, save_settings

    principal.require("accounts.write")
    account = _pocket_account(db, principal, account_id)
    try:
        body = save_settings(db, principal.user, account, payload.model_dump())
        db.commit()
    except PocketBotError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    return body


@router.post("/accounts/{account_id}/pocketoption/bot/activate")
def activate_pocket_bot(account_id: UUID, payload: PocketBotIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from app.services.pocket_bot_service import PocketBotError, activate

    principal.require("accounts.write")
    account = _pocket_account(db, principal, account_id)
    try:
        body = activate(db, principal.user, account, payload.model_dump())
        db.commit()
    except PocketBotError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    return body


@router.post("/accounts/{account_id}/pocketoption/bot/stop")
def stop_pocket_bot(account_id: UUID, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from app.services.pocket_bot_service import PocketBotError, stop

    principal.require("accounts.write")
    account = _pocket_account(db, principal, account_id)
    try:
        body = stop(db, principal.user, account)
        db.commit()
    except PocketBotError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    return body
