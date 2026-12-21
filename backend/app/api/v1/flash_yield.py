from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_db, get_principal
from app.services.admin_user_service import AdminUserError, set_flash_yield_view
from app.services.flash_yield_service import FlashYieldError, access_for, desk, early_exit, list_share_targets, open_position, top_up_position

router = APIRouter(prefix="/flash-yield", tags=["flash-yield"])


class OpenIn(BaseModel):
    amount: str = Field(min_length=1, max_length=32)


class ShareIn(BaseModel):
    enabled: bool = True
    full_access: bool = False


def _ip(request: Request) -> str:
    return (request.client.host if request.client else "") or ""


@router.get("/access")
def get_access(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = access_for(db, principal.user, principal.roles)
    db.commit()
    return body


@router.get("/viewers")
def get_viewers(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("users.manage")
    try:
        body = list_share_targets(db, principal.user, principal.roles)
        db.commit()
        return {"viewers": body}
    except FlashYieldError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc


@router.post("/viewers/{user_id}")
def post_viewer(
    user_id: UUID,
    payload: ShareIn,
    request: Request,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    principal.require("users.manage")
    try:
        body = set_flash_yield_view(
            db,
            principal.user,
            principal.roles,
            user_id,
            payload.enabled,
            _ip(request),
            full_access=payload.full_access,
        )
        db.commit()
        return {
            "id": body["id"],
            "email": body["email"],
            "full_name": body["full_name"],
            "flash_yield_view": body["flash_yield_view"],
            "flash_yield_trade": body.get("flash_yield_trade", False),
        }
    except AdminUserError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc


@router.get("")
def get_desk(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    try:
        body = desk(db, principal.user, principal.roles)
        db.commit()
        return body
    except FlashYieldError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    except Exception:
        db.rollback()
        # Degraded desk: still show wallet + live path so the page does not flash 0 / 7h.
        from sqlalchemy import select

        from app.models.entities import FlashYieldPosition
        from app.services.flash_yield_service import (
            DURATION_HOURS,
            MIN_DEPOSIT,
            PRODUCT_NAME,
            PRODUCT_TAGLINE,
            _duration_hours,
            _view,
        )

        try:
            access = access_for(db, principal.user, principal.roles)
        except Exception:
            access = {
                "visible": True,
                "can_trade": True,
                "can_share": False,
                "wallet_usdt": "0",
                "view_wallet_min": "700",
                "reason": "Flash Yield is temporarily unavailable.",
            }
        active = None
        try:
            row = db.scalar(
                select(FlashYieldPosition)
                .where(
                    FlashYieldPosition.user_id == principal.user.id,
                    FlashYieldPosition.status.in_(("open", "stopping")),
                )
                .order_by(FlashYieldPosition.created_at.desc())
            )
            if row is not None:
                active = _view(row, viewer_id=principal.user.id, can_trade=bool(access.get("can_trade")))
            db.commit()
        except Exception:
            db.rollback()
        return {
            "product": PRODUCT_NAME,
            "tagline": PRODUCT_TAGLINE,
            "visible": bool(access.get("visible", True)),
            "can_trade": bool(access.get("can_trade", False)),
            "access": access,
            "duration_hours": _duration_hours(None) if active is None else active.get("duration_hours", DURATION_HOURS),
            "target_multiplier": "2.00",
            "min_deposit": format(MIN_DEPOSIT, "f"),
            "wallet_usdt": str(access.get("wallet_usdt") or "0"),
            "wallet_currency": "usdttrc20",
            "early_exit_rule": "Stop returns principal plus half of current profit after a short unwind wait",
            "view_wallet_min": str(access.get("view_wallet_min") or "700"),
            "positions": [active] if active else [],
            "active": active,
            "transactions": [],
        }


@router.post("/open")
def post_open(payload: OpenIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    try:
        body = open_position(db, principal.user, payload.amount, ip=_ip(request), roles=principal.roles)
        db.commit()
        return body
    except FlashYieldError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc


@router.post("/topup")
def post_topup(payload: OpenIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    try:
        body = top_up_position(db, principal.user, payload.amount, ip=_ip(request), roles=principal.roles)
        db.commit()
        return body
    except FlashYieldError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc


@router.post("/{position_id}/exit")
def post_exit(position_id: UUID, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    try:
        body = early_exit(db, principal.user, position_id, ip=_ip(request), roles=principal.roles)
        db.commit()
        return body
    except FlashYieldError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
