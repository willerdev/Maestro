"""Register and track user mining servers (IP, specs, expiry)."""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chain_entities import MiningUserServer
from app.models.entities import User

_WARN_DAYS = 7
_HOST_RE = re.compile(r"^(?=.{1,120}$)([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+$")


class MiningServerError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(detail)


def validate_server_fields(*, ip_address: str, specs: str, expires_at) -> tuple[str, str, datetime]:
    return _clean_ip(ip_address), _clean_specs(specs), _parse_expiry(expires_at)


def register_server(
    db: Session,
    user: User,
    *,
    ip_address: str,
    specs: str,
    expires_at,
    label: str = "",
    account_id: UUID | None = None,
    note: str = "",
) -> dict:
    ip, specs_text, ends = validate_server_fields(ip_address=ip_address, specs=specs, expires_at=expires_at)
    now = datetime.now(timezone.utc)
    row = MiningUserServer(
        id=uuid4(),
        organization_id=user.organization_id,
        user_id=user.id,
        account_id=account_id,
        label=(label or "").strip()[:160] or _default_label(ip),
        ip_address=ip,
        specs=specs_text,
        expires_at=ends,
        status="expired" if ends <= now else "active",
        note=(note or "").strip()[:240],
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    return server_payload(row, now=now)


def list_servers(db: Session, user: User, *, include_expired: bool = True) -> list[dict]:
    refresh_expired(db, user.organization_id, user.id)
    rows = list(
        db.scalars(
            select(MiningUserServer)
            .where(MiningUserServer.organization_id == user.organization_id, MiningUserServer.user_id == user.id)
            .order_by(MiningUserServer.expires_at.asc(), MiningUserServer.created_at.desc())
        ).all()
    )
    now = datetime.now(timezone.utc)
    payloads = [server_payload(row, now=now) for row in rows]
    if include_expired:
        return payloads
    return [row for row in payloads if row["status"] == "active"]


def list_org_servers(db: Session, organization_id, *, limit: int = 200) -> list[dict]:
    refresh_expired(db, organization_id)
    rows = list(
        db.scalars(
            select(MiningUserServer)
            .where(MiningUserServer.organization_id == organization_id)
            .order_by(MiningUserServer.expires_at.asc())
            .limit(limit)
        ).all()
    )
    now = datetime.now(timezone.utc)
    return [server_payload(row, now=now) for row in rows]


def refresh_expired(db: Session, organization_id, user_id=None) -> int:
    now = datetime.now(timezone.utc)
    query = select(MiningUserServer).where(
        MiningUserServer.organization_id == organization_id,
        MiningUserServer.status == "active",
        MiningUserServer.expires_at <= now,
    )
    if user_id is not None:
        query = query.where(MiningUserServer.user_id == user_id)
    changed = 0
    for row in db.scalars(query).all():
        row.status = "expired"
        row.updated_at = now
        changed += 1
    if changed:
        db.flush()
    return changed


def server_payload(row: MiningUserServer, *, now: datetime | None = None) -> dict:
    current = now or datetime.now(timezone.utc)
    ends = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    seconds = (ends - current).total_seconds()
    days_left = int(seconds // 86400) if seconds > 0 else 0
    hours_left = max(0, int(seconds // 3600))
    status = "expired" if ends <= current else (row.status or "active")
    return {
        "id": str(row.id),
        "account_id": str(row.account_id) if row.account_id else "",
        "label": row.label or "",
        "ip_address": row.ip_address,
        "specs": row.specs or "",
        "expires_at": ends.isoformat(),
        "status": status,
        "days_left": days_left,
        "hours_left": hours_left,
        "expiring_soon": status == "active" and days_left <= _WARN_DAYS,
        "note": row.note or "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }


def _clean_ip(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        raise MiningServerError(400, "Enter the server IP address")
    if len(raw) > 120:
        raise MiningServerError(400, "Server IP address is too long")
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        pass
    if _HOST_RE.match(raw):
        return raw.lower()
    raise MiningServerError(400, "Enter a valid server IP address or hostname")


def _clean_specs(value: str) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise MiningServerError(400, "Enter the server specs")
    if len(text) > 400:
        raise MiningServerError(400, "Server specs are too long")
    return text


def _parse_expiry(value) -> datetime:
    if value is None or value == "":
        raise MiningServerError(400, "Enter the server expire date")
    if isinstance(value, datetime):
        ends = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    else:
        text = str(value).strip()
        try:
            if len(text) <= 10:
                ends = datetime.fromisoformat(text).replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
            else:
                ends = datetime.fromisoformat(text.replace("Z", "+00:00"))
                if ends.tzinfo is None:
                    ends = ends.replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise MiningServerError(400, "Enter a valid server expire date") from exc
    now = datetime.now(timezone.utc)
    if ends <= now - timedelta(minutes=1):
        raise MiningServerError(400, "Server expire date must be in the future")
    return ends


def _default_label(ip: str) -> str:
    return f"Server {ip}"
