"""Firebase Cloud Messaging for signed-in Maestro phones."""

from __future__ import annotations

import base64
import json
import logging
import time
from datetime import datetime, timezone
from uuid import UUID

import httpx
import jwt
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import DevicePushToken, User
from app.services.user_notice_log import record_user_notice

logger = logging.getLogger(__name__)

_FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_access_token = ""
_access_expires = 0.0
_recent: dict[tuple[str, str, str], float] = {}


class PushError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_table(db: Session) -> None:
    DevicePushToken.__table__.create(bind=db.get_bind(), checkfirst=True)


def push_ready() -> bool:
    return _credentials() is not None


def save_token(db: Session, user: User, token: str, platform: str = "android") -> dict:
    ensure_table(db)
    cleaned = _clean_token(token)
    kind = (platform or "android").strip().lower()[:16] or "android"
    row = db.scalar(select(DevicePushToken).where(DevicePushToken.token == cleaned))
    now = datetime.now(timezone.utc)
    if row is None:
        row = DevicePushToken(user_id=user.id, token=cleaned, platform=kind, updated_at=now)
        db.add(row)
    else:
        row.user_id = user.id
        row.platform = kind
        row.updated_at = now
    db.flush()
    return {"saved": True, "platform": row.platform, "push_ready": push_ready()}


def drop_token(db: Session, user: User, token: str = "") -> dict:
    ensure_table(db)
    cleaned = (token or "").strip()
    query = delete(DevicePushToken).where(DevicePushToken.user_id == user.id)
    if cleaned:
        query = query.where(DevicePushToken.token == cleaned)
    db.execute(query)
    db.flush()
    return {"removed": True}


def push_user_notice(db: Session, user_id, title: str, body: str) -> bool:
    """Send one phone notice. The same title and body are sent once within a few seconds."""
    try:
        uid = user_id if isinstance(user_id, UUID) else UUID(str(user_id))
        heading = str(title or "Maestro").strip()[:200] or "Maestro"
        text = str(body or "").strip()[:1000]
        if not text:
            return False
        key = (str(uid), heading, text)
        now = time.monotonic()
        previous = _recent.get(key)
        if previous is not None and now - previous < 20:
            return False
        _recent[key] = now
        if len(_recent) > 500:
            cutoff = now - 20
            for item, seen in list(_recent.items()):
                if seen < cutoff:
                    _recent.pop(item, None)
        return _deliver(db, uid, heading, text)
    except Exception:
        logger.warning("push_notice_failed", exc_info=True)
        return False


def send_test(db: Session, user: User) -> dict:
    ensure_table(db)
    if not push_ready():
        raise PushError(400, "Phone push is not configured yet. Add FIREBASE_SERVICE_ACCOUNT_JSON on the server.")
    tokens = db.scalars(select(DevicePushToken).where(DevicePushToken.user_id == user.id)).all()
    if not tokens:
        raise PushError(400, "Allow notifications on this phone, then try the test again.")
    sent = _deliver(
        db,
        user.id,
        "Maestro notification test",
        "Phone alerts are working. Deposit, withdrawal, and account notices can arrive here.",
    )
    if not sent:
        raise PushError(502, "The phone notice could not be sent. Try again in a moment.")
    return {"sent": True}


def _deliver(db: Session, user_id: UUID, title: str, body: str) -> bool:
    ensure_table(db)
    if not push_ready():
        return False
    tokens = db.scalars(select(DevicePushToken.token).where(DevicePushToken.user_id == user_id)).all()
    if not tokens:
        return False
    sent = 0
    error = ""
    for token in tokens:
        status, detail = _send(token, title, body)
        if status == "sent":
            sent += 1
        else:
            error = detail or status
            if status == "gone":
                db.execute(delete(DevicePushToken).where(DevicePushToken.token == token))
    record_user_notice(
        db,
        user_id,
        channel="push",
        title=title,
        body=body,
        status="sent" if sent else "failed",
        provider="fcm",
        error="" if sent else error,
    )
    return sent > 0


def _send(token: str, title: str, body: str) -> tuple[str, str]:
    creds = _credentials()
    if creds is None:
        return "skipped", "push_not_configured"
    try:
        access = _google_access_token(creds)
    except Exception:
        logger.warning("fcm_auth_failed", exc_info=True)
        return "failed", "fcm_auth_failed"
    project = creds["project_id"]
    payload = {
        "message": {
            "token": token,
            "notification": {"title": title, "body": body},
            "android": {
                "priority": "HIGH",
                "notification": {"channel_id": "maestro", "sound": "default"},
            },
            "data": {"title": title, "body": body},
        }
    }
    try:
        with httpx.Client(timeout=8) as client:
            response = client.post(
                f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",
                headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json"},
                json=payload,
            )
    except httpx.HTTPError:
        logger.warning("fcm_http_failed", exc_info=True)
        return "failed", "fcm_http"
    if response.status_code < 300:
        return "sent", ""
    detail = _error_code(response)
    if response.status_code in {404, 400} and detail in {"UNREGISTERED", "NOT_FOUND"}:
        return "gone", detail
    if response.status_code == 400 and "registration token" in (response.text or "").lower():
        return "gone", detail or "INVALID_ARGUMENT"
    return "failed", detail or f"http_{response.status_code}"


def _google_access_token(creds: dict) -> str:
    global _access_token, _access_expires
    now = time.time()
    if _access_token and now < _access_expires - 60:
        return _access_token
    assertion = jwt.encode(
        {
            "iss": creds["client_email"],
            "scope": _FCM_SCOPE,
            "aud": creds.get("token_uri") or _TOKEN_URL,
            "iat": int(now),
            "exp": int(now) + 3600,
        },
        creds["private_key"],
        algorithm="RS256",
    )
    with httpx.Client(timeout=8) as client:
        response = client.post(
            creds.get("token_uri") or _TOKEN_URL,
            data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion},
        )
    response.raise_for_status()
    body = response.json()
    token = str(body.get("access_token") or "")
    if not token:
        raise RuntimeError("Google did not return an access token")
    _access_token = token
    _access_expires = now + int(body.get("expires_in") or 3600)
    return token


def _credentials() -> dict | None:
    raw = (get_settings().firebase_service_account_json or "").strip()
    if not raw:
        return None
    if not raw.startswith("{"):
        try:
            raw = base64.b64decode(raw).decode()
        except Exception:
            return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if not data.get("private_key") or not data.get("client_email") or not data.get("project_id"):
        return None
    return data


def _clean_token(token: str) -> str:
    cleaned = str(token or "").strip()
    if len(cleaned) < 20 or len(cleaned) > 512:
        raise PushError(400, "That phone notification token is not valid")
    return cleaned


def _error_code(response: httpx.Response) -> str:
    try:
        body = response.json()
    except Exception:
        return f"http_{response.status_code}"
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return f"http_{response.status_code}"
    for item in error.get("details") or []:
        if isinstance(item, dict) and item.get("errorCode"):
            return str(item["errorCode"])[:80]
    return str(error.get("status") or f"http_{response.status_code}")[:80]
