"""Modelo de datos del servicio tickets (base de datos propia).

Los usuarios viven en identity: aquí solo se guardan su UUID y una copia del
nombre para mostrar (desnormalización intencional entre servicios).
"""
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


REQUEST_OFFSET = 4820   # INC-4821, INC-4822...
TICKET_OFFSET = 1000    # TK-1001, TK-1002...


class SupportRequest(Base):
    """Solicitud del empleado. Se intenta resolver por autoservicio antes de crear un ticket."""
    __tablename__ = "support_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requester_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    requester_name: Mapped[str] = mapped_column(String(150), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    subcategory: Mapped[str | None] = mapped_column(String(60))
    since: Mapped[str | None] = mapped_column(String(40))
    scope: Mapped[str | None] = mapped_column(String(20))
    error_message: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(200))
    impact: Mapped[str | None] = mapped_column(String(20))
    inventory_tag: Mapped[str | None] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="autoservicio")
    feedback: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"))

    @property
    def code(self) -> str:
        return f"INC-{self.id + REQUEST_OFFSET}"


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[int | None] = mapped_column(Integer)
    requester_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    requester_name: Mapped[str] = mapped_column(String(150), nullable=False)
    requester_email: Mapped[str | None] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    subcategory: Mapped[str | None] = mapped_column(String(80))
    location: Mapped[str | None] = mapped_column(String(200))
    impact: Mapped[str | None] = mapped_column(String(20))
    inventory_tag: Mapped[str | None] = mapped_column(String(60))
    type: Mapped[str] = mapped_column(String(20), nullable=False, default="incidente")
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="media")
    # Ciclo de vida interno (FR-17): nuevo → asignado → en_proceso ⇄ en_espera_usuario → resuelto → cerrado
    # además: escalado (regresa al supervisor) y cancelado (lo cancela el empleado).
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="nuevo", index=True)
    assignee_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    assignee_name: Mapped[str | None] = mapped_column(String(150))
    pending_action: Mapped[str | None] = mapped_column(Text)
    attempted_steps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    suggestion_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    answers: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    resolution_text: Mapped[str | None] = mapped_column(Text)
    resolved_by_name: Mapped[str | None] = mapped_column(String(150))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[str | None] = mapped_column(String(20))
    rating: Mapped[int | None] = mapped_column(Integer)
    rating_comment: Mapped[str | None] = mapped_column(Text)
    reopen_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    kb_draft_id: Mapped[str | None] = mapped_column(String(50))
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    events: Mapped[list["TicketEvent"]] = relationship(back_populates="ticket", order_by="TicketEvent.created_at",
                                                       cascade="all, delete-orphan")

    @property
    def code(self) -> str:
        return f"TK-{self.id + TICKET_OFFSET}"


class TicketEvent(Base):
    """Conversación, bitácora del sistema y notas internas de un ticket."""
    __tablename__ = "ticket_events"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)          # sistema | empleado | tecnico | supervisor
    internal: Mapped[bool] = mapped_column(nullable=False, default=False)   # nota interna: el empleado no la ve
    author_id: Mapped[UUID | None] = mapped_column(Uuid)
    author_name: Mapped[str] = mapped_column(String(150), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    ticket: Mapped[Ticket] = relationship(back_populates="events")


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("support_requests.id", ondelete="CASCADE"), index=True)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[UUID | None] = mapped_column(ForeignKey("ticket_events.id", ondelete="SET NULL"))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    uploaded_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)   # estado | respuesta | resuelto | aviso_global
    tag: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    ticket_code: Mapped[str | None] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(String(20))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


Index("ix_notifications_user_created", Notification.user_id, Notification.created_at)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    user_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    preferences: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
