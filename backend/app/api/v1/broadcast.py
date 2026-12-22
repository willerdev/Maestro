from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core.database import get_db
from app.services.broadcast_service import BroadcastError, clear_alert, current_alert, send_alert

router = APIRouter()


class BroadcastIn(BaseModel):
    title: str = ""
    body: str = ""


def _fail(exc: BroadcastError) -> None:
    raise HTTPException(exc.status, exc.detail) from exc


@router.get("/broadcast")
def get_broadcast(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    body = current_alert(db, principal.user)
    db.commit()
    return body


@router.post("/broadcast")
def post_broadcast(payload: BroadcastIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("users.manage")
    try:
        body = send_alert(db, principal.user, title=payload.title, body=payload.body)
        db.commit()
    except BroadcastError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/broadcast/clear")
def post_clear(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("users.manage")
    body = clear_alert(db, principal.user)
    db.commit()
    return body
