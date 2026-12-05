"""Register and track user mining servers (IP, specs, expiry, agent heartbeats)."""

from __future__ import annotations

import ipaddress
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chain_entities import MiningUserServer
from app.models.entities import User

_WARN_DAYS = 7
_ONLINE_SECONDS = 180
_HOST_RE = re.compile(
    r"^(?=.{1,120}$)([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+$"
)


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
    token = _new_agent_token()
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
        agent_token=token,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    payload = server_payload(row, now=now, include_token=True)
    return payload


def rotate_agent_token(db: Session, user: User, server_id: UUID) -> dict:
    row = _owned_server(db, user, server_id)
    row.agent_token = _new_agent_token()
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return server_payload(row, include_token=True)


def reveal_agent_token(db: Session, user: User, server_id: UUID) -> dict:
    """Return the existing agent token for the owner (not listed in normal GETs)."""
    row = _owned_server(db, user, server_id)
    if not (row.agent_token or "").strip():
        row.agent_token = _new_agent_token()
        row.updated_at = datetime.now(timezone.utc)
        db.flush()
    return server_payload(row, include_token=True)


def request_agent_restart(db: Session, user: User, server_id: UUID) -> dict:
    """Queue a restart for the Windows/Linux agent. Delivered on the next heartbeat."""
    row = _owned_server(db, user, server_id)
    row.agent_command = "restart"
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    payload = server_payload(row, now=datetime.now(timezone.utc))
    payload["command_queued"] = "restart"
    payload["detail"] = "Restart queued. The agent will restart on its next heartbeat (usually within 30 seconds) if it is online."
    return payload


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


def list_online_servers(db: Session, organization_id=None, user: User | None = None) -> list[dict]:
    if user is not None:
        rows = list_servers(db, user)
    elif organization_id is not None:
        rows = list_org_servers(db, organization_id)
    else:
        return []
    return [row for row in rows if row.get("online")]


def apply_heartbeat(db: Session, token: str, body: dict) -> dict:
    raw = str(token or "").strip()
    if not raw:
        raise MiningServerError(401, "Missing agent token")
    row = db.scalar(select(MiningUserServer).where(MiningUserServer.agent_token == raw))
    if row is None:
        raise MiningServerError(401, "Unknown agent token")
    now = datetime.now(timezone.utc)
    ends = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if ends <= now:
        row.status = "expired"
        row.updated_at = now
        db.flush()
        raise MiningServerError(403, "This mining server has expired")
    row.hostname = str(body.get("hostname") or "")[:160]
    row.platform = str(body.get("platform") or "")[:160]
    row.cpu_model = str(body.get("cpu_model") or "")[:160]
    row.cpu_cores = max(0, int(body.get("cpu_cores") or 0))
    row.cpu_percent = _decimal(body.get("cpu_percent"))
    row.ram_total_mb = max(0, int(body.get("ram_total_mb") or 0))
    row.ram_used_mb = max(0, int(body.get("ram_used_mb") or 0))
    row.ram_percent = _decimal(body.get("ram_percent"))
    row.disk_total_gb = _decimal(body.get("disk_total_gb"))
    row.disk_used_gb = _decimal(body.get("disk_used_gb"))
    row.hashrate = _decimal(body.get("hashrate"))
    row.mining_active = bool(body.get("mining_active"))
    row.agent_version = str(body.get("agent_version") or "")[:40]
    reported_ip = str(body.get("ip_address") or "").strip()
    if reported_ip:
        try:
            row.ip_address = _clean_ip(reported_ip)
        except MiningServerError:
            pass
    row.last_seen = now
    row.updated_at = now
    pending = (getattr(row, "agent_command", None) or "").strip().lower()
    if pending:
        row.agent_command = ""
    db.flush()
    payload = server_payload(row, now=now)
    if pending:
        payload["command"] = pending
    return payload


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


def server_payload(row: MiningUserServer, *, now: datetime | None = None, include_token: bool = False) -> dict:
    current = now or datetime.now(timezone.utc)
    ends = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    seconds = (ends - current).total_seconds()
    days_left = int(seconds // 86400) if seconds > 0 else 0
    hours_left = max(0, int(seconds // 3600))
    status = "expired" if ends <= current else (row.status or "active")
    last_seen = row.last_seen
    if last_seen is not None and last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    online = bool(last_seen and (current - last_seen).total_seconds() <= _ONLINE_SECONDS and status == "active")
    payload = {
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
        "hostname": row.hostname or "",
        "platform": row.platform or "",
        "cpu_model": row.cpu_model or "",
        "cpu_cores": int(row.cpu_cores or 0),
        "cpu_percent": float(row.cpu_percent or 0),
        "ram_total_mb": int(row.ram_total_mb or 0),
        "ram_used_mb": int(row.ram_used_mb or 0),
        "ram_percent": float(row.ram_percent or 0),
        "disk_total_gb": float(row.disk_total_gb or 0),
        "disk_used_gb": float(row.disk_used_gb or 0),
        "hashrate": float(row.hashrate or 0),
        "mining_active": bool(row.mining_active),
        "agent_version": row.agent_version or "",
        "agent_command_pending": bool((getattr(row, "agent_command", None) or "").strip()),
        "last_seen": last_seen.isoformat() if last_seen else "",
        "online": online,
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }
    if include_token:
        payload["agent_token"] = row.agent_token or ""
    return payload


def _owned_server(db: Session, user: User, server_id: UUID) -> MiningUserServer:
    row = db.get(MiningUserServer, server_id)
    if row is None or row.user_id != user.id or row.organization_id != user.organization_id:
        raise MiningServerError(404, "Mining server not found")
    return row


def _new_agent_token() -> str:
    return secrets.token_urlsafe(32)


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


def _decimal(value) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return Decimal("0")
