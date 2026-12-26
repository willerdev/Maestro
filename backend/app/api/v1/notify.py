from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_db, get_principal
from app.services.fcm_service import PushError, drop_token, list_pushed_items, save_token, send_test
from app.services.notify_pref_service import NotifyPrefError, pref_view, save_prefs, send_notify_test_email

router = APIRouter(prefix="/notify", tags=["notify"])


class NotifyPrefIn(BaseModel):
    phone: str | None = None
    whatsapp_alerts: bool | None = None
    trade_alerts: bool | None = None
    email_alerts: bool | None = None


class PushTokenIn(BaseModel):
    token: str = ""
    platform: str = "android"


@router.get("/prefs")
def get_prefs(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    body = pref_view(db, principal.user)
    db.commit()
    return body


@router.put("/prefs")
def put_prefs(payload: NotifyPrefIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = save_prefs(
            db,
            principal.user,
            phone=payload.phone,
            whatsapp_alerts=payload.whatsapp_alerts,
            trade_alerts=payload.trade_alerts,
            email_alerts=payload.email_alerts,
        )
        db.commit()
    except NotifyPrefError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    return body


@router.post("/email/test")
def test_notify_email(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = send_notify_test_email(db, principal.user)
        db.commit()
    except NotifyPrefError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    return body


@router.post("/push-token")
def register_push_token(payload: PushTokenIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = save_token(db, principal.user, payload.token, payload.platform)
        db.commit()
    except PushError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    return body


@router.delete("/push-token")
def unregister_push_token(
    payload: PushTokenIn | None = None,
    token: str = "",
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    chosen = token or (payload.token if payload is not None else "")
    body = drop_token(db, principal.user, chosen)
    db.commit()
    return body


@router.get("/pushed")
def get_pushed_items(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    body = list_pushed_items(db, principal.user.id)
    db.commit()
    return body


@router.post("/push/test")
def test_notify_push(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = send_test(db, principal.user)
        db.commit()
    except PushError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc
    return body
