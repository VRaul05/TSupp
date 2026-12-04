"""Contratos (entrada/salida) de la API de tickets. JSON en camelCase."""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Category = Literal["ti", "edificio", "otro"]
Impact = Literal["bloqueante", "parcial", "bajo"]
Scope = Literal["individual", "area", "unknown"]
Priority = Literal["baja", "media", "alta", "critica"]
TicketType = Literal["incidente", "solicitud", "consulta"]
Status = Literal["nuevo", "asignado", "en_proceso", "en_espera_usuario", "resuelto", "cerrado", "cancelado", "escalado"]


class Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


# ---------------- Adjuntos ----------------

class AttachmentOut(Camel):
    id: UUID
    name: str
    size: int
    type: str
    url: str


# ---------------- Solicitudes ----------------

class RequestCreate(Camel):
    category: Category
    subcategory: str | None = Field(default=None, max_length=60)
    since: str | None = Field(default=None, max_length=40)
    scope: Scope | None = None
    error_message: str | None = Field(default=None, max_length=2000)
    location: str | None = Field(default=None, max_length=200)
    impact: Impact | None = None
    inventory_tag: str | None = Field(default=None, max_length=60)
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=10, max_length=4000)


class FeedbackIn(Camel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)
    aspects: list[str] = Field(default_factory=list, max_length=10)


class EscalateIn(Camel):
    suggestion_ids: list[str] = Field(default_factory=list, max_length=20)
    attempted_steps: int = Field(default=0, ge=0, le=50)


class RequestOut(Camel):
    id: str
    category: Category
    subcategory: str | None
    since: str | None
    scope: str | None
    error_message: str | None
    location: str | None
    impact: str | None
    inventory_tag: str | None
    title: str
    description: str
    attachments: list[AttachmentOut]
    status: Literal["autoservicio", "resuelta_autoservicio", "escalada"]
    created_at: datetime
    resolved_at: datetime | None
    ticket_id: str | None
    feedback: FeedbackIn | None


# ---------------- Tickets ----------------

class PersonOut(Camel):
    id: UUID | None
    name: str
    team: str | None = None
    email: str | None = None


class EventOut(Camel):
    id: UUID
    kind: str
    author: str
    author_id: UUID | None
    text: str
    at: datetime
    internal: bool
    edited_at: datetime | None
    attachments: list[AttachmentOut]


class ResolutionOut(Camel):
    technician: str
    team: str
    at: datetime
    text: str
    attachments: list[AttachmentOut]


class RatingOut(Camel):
    rating: int
    comment: str


class AnswerItem(Camel):
    question: str = Field(max_length=300)
    answer: str = Field(max_length=2000)


class TicketOut(Camel):
    id: str
    request_id: str | None
    title: str
    description: str
    category: Category
    subcategory: str | None
    location: str | None
    impact: str | None
    inventory_tag: str | None
    type: TicketType
    priority: Priority
    status: Status
    status_label: str
    created_at: datetime
    updated_at: datetime
    queue_position: int | None
    estimated_response: str
    sla_due_at: datetime | None
    requester: PersonOut
    technician: PersonOut | None
    pending_action: str | None
    attachments: list[AttachmentOut]
    attempted_steps: int
    suggestion_ids: list[str]
    answers: list[AnswerItem]
    events: list[EventOut]
    resolution: ResolutionOut | None
    resolved_at: datetime | None
    closed_at: datetime | None
    closed_by: str | None
    service_rating: RatingOut | None
    reopen_count: int
    can_reopen: bool
    auto_close_at: datetime | None
    kb_draft_id: str | None


class TicketCreate(Camel):
    """Ticket registrado directamente por soporte (p. ej. reporte telefónico)."""
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=10, max_length=4000)
    category: Category
    subcategory: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=200)
    type: TicketType = "incidente"
    priority: Priority = "media"
    requester_name: str = Field(min_length=2, max_length=150)
    answers: list[AnswerItem] = Field(default_factory=list, max_length=30)


class TicketUpdate(Camel):
    category: Category | None = None
    subcategory: str | None = Field(default=None, max_length=80)
    type: TicketType | None = None
    priority: Priority | None = None
    answers: list[AnswerItem] | None = Field(default=None, max_length=30)


class CommentIn(Camel):
    text: str = Field(min_length=1, max_length=4000)
    internal: bool = False


class CommentEdit(Camel):
    text: str = Field(min_length=1, max_length=4000)


class StatusIn(Camel):
    status: Status
    reason: str | None = Field(default=None, max_length=500)


class AssignIn(Camel):
    agent_id: UUID


class InfoRequestIn(Camel):
    message: str = Field(min_length=8, max_length=500)
    notify: bool = True


class ResolveIn(Camel):
    solution: str = Field(min_length=20, max_length=4000)
    save_knowledge: bool = False


class EscalateToSupervisorIn(Camel):
    reason: str = Field(min_length=3, max_length=200)
    comment: str | None = Field(default=None, max_length=1000)


class ReasonIn(Camel):
    reason: str = Field(default="", max_length=1000)


class RateIn(Camel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class AgentOut(Camel):
    id: UUID
    name: str
    email: str
    open_tickets: int


# ---------------- Notificaciones ----------------

class NotificationOut(Camel):
    id: UUID
    type: str
    tag: str
    title: str
    ticket_id: str | None
    body: str
    quote: str | None
    domain: str | None
    at: datetime
    read: bool


class PreferencesIO(Camel):
    email_copy: bool = True
    push: bool = False
    reminders: bool = True
