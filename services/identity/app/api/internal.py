"""API interna: solo la usan otros servicios de TSupp.

El gateway NO publica /internal; además, cada llamada debe traer la cabecera
X-Service-Token con el secreto compartido entre servicios.

- POST /internal/v1/introspect  → valida un token de usuario (kb-ai, tickets)
- GET  /internal/v1/users        → lista usuarios por rol (tickets: asignación)
- GET  /internal/v1/users/{id}   → datos públicos de un usuario
- POST /internal/v1/audit        → registra un evento de auditoría (kb-ai, tickets)
"""
import hmac
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Db
from app.core.config import settings
from app.core.security import SESSION_IDLE_MINUTES, as_utc, decode_access_token, now_utc
from app.models.auth import AuditEvent, AuthSession
from app.models.user import User


def require_service(x_service_token: Annotated[str | None, Header()] = None) -> str:
    if not x_service_token or not hmac.compare_digest(x_service_token, settings.internal_service_token):
        raise HTTPException(401, "Invalid service credentials")
    return x_service_token


router = APIRouter(prefix="/internal/v1", tags=["Interna (entre servicios)"],
                   dependencies=[Depends(require_service)])


class PublicUser(BaseModel):
    id: UUID
    name: str
    email: str
    role: Literal["employee", "support_agent", "supervisor"]
    is_active: bool


class IntrospectRequest(BaseModel):
    token: str = Field(min_length=10, max_length=4096)


class IntrospectResponse(BaseModel):
    active: bool
    user: PublicUser | None = None
    session_id: UUID | None = None


class AuditRequest(BaseModel):
    actor_id: UUID | None = None
    action: str = Field(min_length=3, max_length=80)
    target: str = Field(min_length=1, max_length=255)
    source_service: str = Field(min_length=2, max_length=40)


def _public(user: User) -> PublicUser:
    return PublicUser(id=user.id, name=user.name, email=user.email, role=user.role, is_active=user.is_active)


@router.post("/introspect", response_model=IntrospectResponse)
def introspect(payload: IntrospectRequest, db: Db):
    """Misma validación que usa identity para sus propias rutas (sesión viva y no revocada)."""
    try:
        claims = decode_access_token(payload.token)
        user_id, session_id = UUID(claims["sub"]), UUID(claims["sid"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return IntrospectResponse(active=False)
    session = db.scalar(select(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == user_id))
    user = db.get(User, user_id)
    now = now_utc()
    if (
        session is None or user is None or not user.is_active or session.revoked_at is not None
        or now >= as_utc(session.expires_at)
        or now - as_utc(session.last_seen_at) > timedelta(minutes=SESSION_IDLE_MINUTES)
    ):
        return IntrospectResponse(active=False)
    session.last_seen_at = now  # la actividad en otros servicios también mantiene viva la sesión
    db.commit()
    return IntrospectResponse(active=True, user=_public(user), session_id=session.id)


@router.get("/users", response_model=list[PublicUser])
def list_users(db: Db, role: Annotated[str | None, Query(max_length=32)] = None,
               active: bool = True):
    query = select(User).order_by(User.name)
    if role:
        query = query.where(User.role == role)
    if active:
        query = query.where(User.is_active.is_(True))
    return [_public(u) for u in db.scalars(query).all()]


@router.get("/users/{user_id}", response_model=PublicUser)
def get_user(user_id: UUID, db: Db):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    return _public(user)


@router.post("/audit", status_code=201)
def record_audit(payload: AuditRequest, db: Db):
    """La auditoría sigue centralizada y append-only aunque el evento ocurra en otro servicio."""
    actor_id = payload.actor_id if payload.actor_id and db.get(User, payload.actor_id) else None
    db.add(AuditEvent(actor_id=actor_id, action=payload.action,
                      target=f"{payload.source_service}:{payload.target}"[:255]))
    db.commit()
    return {"recorded": True}
