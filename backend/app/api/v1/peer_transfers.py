from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core.database import get_db
from app.core.rate_limit import WindowLimiter
from app.services.peer_transfer_service import PeerTransferError, cancel_transfer, overview, start_transfer

router = APIRouter()
_limiter = WindowLimiter()


class TransferIn(BaseModel):
    kind: str
    amount: str
    email: str = Field(min_length=3, max_length=320)


def _fail(exc: PeerTransferError) -> None:
    raise HTTPException(exc.status, exc.detail) from exc


@router.get("/peer-transfers")
def get_transfers(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    body = overview(db, principal.user)
    db.commit()
    return body


@router.post("/peer-transfers")
def post_transfer(payload: TransferIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if _limiter.hit(f"peer:{principal.user.id}", limit=8, window_seconds=600):
        raise HTTPException(429, "Wait a few minutes before starting another transfer")
    try:
        body = start_transfer(db, principal.user, kind=payload.kind, amount=payload.amount, email=payload.email)
        db.commit()
    except PeerTransferError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/peer-transfers/{transfer_id}/cancel")
def post_cancel(transfer_id: UUID, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    try:
        body = cancel_transfer(db, principal.user, transfer_id)
        db.commit()
    except PeerTransferError as exc:
        db.rollback()
        _fail(exc)
    return body
