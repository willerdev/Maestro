from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_db, get_principal
from app.services.admin_user_service import AdminUserError, set_flash_yield_view
from app.services.flash_yield_service import FlashYieldError, access_for, desk, early_exit, list_share_targets, open_position

router = APIRouter(prefix="/flash-yield", tags=["flash-yield"])


class OpenIn(BaseModel):
    amount: str = Field(min_length=1, max_length=32)


class ShareIn(BaseModel):
    enabled: bool = True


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
        body = set_flash_yield_view(db, principal.user, principal.roles, user_id, payload.enabled, _ip(request))
        db.commit()
        return {
            "id": body["id"],
            "email": body["email"],
            "full_name": body["full_name"],
            "flash_yield_view": body["flash_yield_view"],
        }
    except AdminUserError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc


@router.get("")
def get_desk(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = desk(db, principal.user, principal.roles)
    db.commit()
    return body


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
