from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core.database import get_db
from app.core.rate_limit import WindowLimiter
from app.services.support_service import SupportError, ask, home, read_thread

router = APIRouter()
_limiter = WindowLimiter()


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    thread_id: UUID | None = None
    topic: str = ""


def _fail(exc: SupportError) -> None:
    raise HTTPException(exc.status, exc.detail) from exc


@router.get("/support")
def get_support(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    body = home(db, principal.user)
    db.commit()
    return body


@router.get("/support/threads/{thread_id}")
def get_thread(thread_id: UUID, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        return read_thread(db, principal.user, thread_id)
    except SupportError as exc:
        _fail(exc)


@router.post("/support/ask")
def post_ask(payload: AskIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if _limiter.hit(f"support:{principal.user.id}", limit=20, window_seconds=600):
        raise HTTPException(429, "Wait a few minutes before sending another support question")
    try:
        body = ask(db, principal.user, payload.message, thread_id=payload.thread_id, topic=payload.topic)
        db.commit()
    except SupportError as exc:
        db.rollback()
        _fail(exc)
    return body
