from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_db, get_principal
from app.services.flash_yield_service import FlashYieldError, access_for, desk, early_exit, open_position

router = APIRouter(prefix="/flash-yield", tags=["flash-yield"])


class OpenIn(BaseModel):
    amount: str = Field(min_length=1, max_length=32)


def _ip(request: Request) -> str:
    return (request.client.host if request.client else "") or ""


@router.get("/access")
def get_access(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = access_for(db, principal.user, principal.roles)
    db.commit()
    return body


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
