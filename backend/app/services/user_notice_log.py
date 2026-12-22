"""Persist notices the user received or that were sent to WhatsApp, Telegram, or email."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.entities import Notification, NotificationDelivery

logger = logging.getLogger(__name__)


def record_user_notice(
    db: Session,
    user_id,
    *,
    channel: str,
    title: str,
    body: str,
    status: str,
    provider: str = "",
    error: str = "",
) -> Notification | None:
    try:
        uid = user_id if isinstance(user_id, UUID) else UUID(str(user_id))
        with db.begin_nested():
            note = Notification(
                user_id=uid,
                channel=str(channel or "in_app")[:24],
                title=str(title or "Maestro")[:200],
                body=str(body or ""),
                status=str(status or "pending")[:32],
            )
            db.add(note)
            db.flush()
            db.add(
                NotificationDelivery(
                    notification_id=note.id,
                    channel=note.channel,
                    provider=str(provider or "")[:40],
                    status=note.status,
                    error_code=str(error or "")[:80],
                )
            )
            db.flush()
            return note
    except Exception:
        logger.warning("user_notice_log_failed", exc_info=True)
        return None
