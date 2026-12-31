from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core.database import get_db
from app.services.privacy_service import (
    PrivacyError,
    delete_user_data,
    export_user_data,
    opt_out_investment,
    privacy_status,
)

router = APIRouter()


class DeletionIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)
    confirm: str = Field(default="", max_length=20)


def _fail(exc: PrivacyError) -> None:
    raise HTTPException(exc.status, exc.detail) from exc


@router.get("/me/privacy")
def get_privacy(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return privacy_status(db, principal.user)


@router.get("/me/export")
def get_export(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    body = export_user_data(db, principal.user)
    payload = json.dumps(body, indent=2)
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=maestro-data-export.json"},
    )


@router.post("/investor-desk/opt-out")
def post_opt_out(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = opt_out_investment(db, principal.user)
        db.commit()
    except PrivacyError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/me/deletion")
def post_deletion(payload: DeletionIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = delete_user_data(db, principal.user, payload.password, payload.confirm)
        db.commit()
    except PrivacyError as exc:
        db.rollback()
        _fail(exc)
    return body
