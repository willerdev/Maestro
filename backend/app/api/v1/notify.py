from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_db, get_principal
from app.services.notify_pref_service import NotifyPrefError, pref_view, save_prefs, send_notify_test_email

router = APIRouter(prefix="/notify", tags=["notify"])


class NotifyPrefIn(BaseModel):
    phone: str | None = None
    whatsapp_alerts: bool | None = None
    trade_alerts: bool | None = None
    email_alerts: bool | None = None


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
