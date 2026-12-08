"""Notificaciones del usuario y sus preferencias (FR-14). Antes vivían en localStorage."""
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update

from app.api.deps import CurrentUser, Db
from app.models.tickets import Notification, NotificationPreference
from app.schemas.tickets import NotificationOut, PreferencesIO
from app.services.lifecycle import now_utc

router = APIRouter(prefix="/api/v1/notificaciones", tags=["Notificaciones"])


def to_out(n: Notification) -> NotificationOut:
    return NotificationOut(id=n.id, type=n.type, tag=n.tag, title=n.title, ticket_id=n.ticket_code, body=n.body,
                           quote=n.quote, domain=n.domain, at=n.created_at, read=n.read_at is not None)


@router.get("", response_model=list[NotificationOut])
def list_notifications(db: Db, user: CurrentUser):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.created_at.desc()).limit(100)).all()
    return [to_out(n) for n in rows]


@router.post("/{notification_id}/leida", response_model=NotificationOut)
def mark_read(notification_id: UUID, db: Db, user: CurrentUser):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    if n.read_at is None:
        n.read_at = now_utc()
        db.commit()
    return to_out(n)


@router.post("/leer-todas")
def mark_all_read(db: Db, user: CurrentUser):
    result = db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
                        .values(read_at=now_utc()))
    db.commit()
    return {"updated": result.rowcount}


@router.get("/preferencias", response_model=PreferencesIO)
def get_preferences(db: Db, user: CurrentUser):
    pref = db.get(NotificationPreference, user.id)
    return PreferencesIO(**(pref.preferences if pref else {}))


@router.put("/preferencias", response_model=PreferencesIO)
def save_preferences(payload: PreferencesIO, db: Db, user: CurrentUser):
    pref = db.get(NotificationPreference, user.id)
    if pref is None:
        pref = NotificationPreference(user_id=user.id)
        db.add(pref)
    pref.preferences, pref.updated_at = payload.model_dump(), now_utc()
    db.commit()
    return payload
