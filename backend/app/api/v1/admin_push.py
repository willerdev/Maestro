from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_db, get_principal
from app.services.admin_push_service import AdminPushError, list_app_users, save_app_version, send_person_push

router = APIRouter()


class AppVersionIn(BaseModel):
    version: str = ""
    version_code: int = 0
    platform: str = "android"


class PersonPushIn(BaseModel):
    user_id: str = ""
    email: str = ""
    title: str = ""
    body: str = ""


def _fail(exc: AdminPushError) -> None:
    raise HTTPException(exc.status, exc.detail) from exc


@router.post("/notify/app-version")
def post_app_version(payload: AppVersionIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = save_app_version(db, principal.user, payload.version, payload.version_code, payload.platform)
        db.commit()
    except AdminPushError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.get("/admin/app-users")
def get_app_users(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = list_app_users(db, principal.user)
        db.commit()
    except AdminPushError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/admin/push")
def post_person_push(payload: PersonPushIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = send_person_push(
            db,
            principal.user,
            user_id=payload.user_id,
            email=payload.email,
            title=payload.title,
            body=payload.body,
        )
        db.commit()
    except AdminPushError as exc:
        db.rollback()
        _fail(exc)
    return body
