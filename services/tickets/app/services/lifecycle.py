"""Reglas de negocio del ciclo de vida de un ticket (FR-12, FR-14, FR-15, FR-17).

Estados internos y transiciones permitidas:

    nuevo ──asignar──▶ asignado ──iniciar──▶ en_proceso ──resolver──▶ resuelto ──confirmar──▶ cerrado
                          │                   │   ▲                     │  (o 5 días hábiles)     │
                          │                   ▼   │                     └──reabrir──┐            │
                          │           en_espera_usuario                             ▼            │
                          └──escalar──▶ escalado ◀──escalar──              en_proceso ◀─reabrir──┘ (≤10 días)
    cancelado: el empleado puede cancelar mientras el ticket no esté resuelto.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.tickets import Notification, Ticket, TicketEvent

STATUSES = ("nuevo", "asignado", "en_proceso", "en_espera_usuario", "resuelto", "cerrado", "cancelado", "escalado")
OPEN_STATUSES = ("nuevo", "asignado", "en_proceso", "en_espera_usuario", "escalado")
TRANSITIONS: dict[str, set[str]] = {
    "nuevo": {"asignado", "cancelado"},
    "asignado": {"en_proceso", "escalado", "cancelado", "asignado"},
    "en_proceso": {"en_espera_usuario", "resuelto", "escalado", "cancelado"},
    "en_espera_usuario": {"en_proceso", "resuelto", "escalado", "cancelado"},
    "escalado": {"asignado", "cancelado"},
    "resuelto": {"cerrado", "en_proceso"},
    "cerrado": {"en_proceso"},
    "cancelado": set(),
}
STATUS_LABEL = {
    "nuevo": "Recibido", "asignado": "Asignado", "en_proceso": "En proceso",
    "en_espera_usuario": "Esperando tu respuesta", "resuelto": "Resuelto", "cerrado": "Cerrado",
    "cancelado": "Cancelado", "escalado": "En revisión del supervisor",
}

# Prioridad sugerida a partir del impacto que declara el empleado (Intake & Prioritization).
PRIORITY_FROM_IMPACT = {"bloqueante": "alta", "parcial": "media", "bajo": "baja"}
# Horas de SLA por prioridad (configuración inicial; System Parameters & Catalogs).
SLA_HOURS = {"critica": 4, "alta": 8, "media": 24, "baja": 72}
PRIORITY_RANK = {"critica": 0, "alta": 1, "media": 2, "baja": 3}
ESTIMATES = {"ti": "Menos de 2 horas", "edificio": "Menos de 4 horas", "otro": "Menos de 8 horas"}
CATEGORY_TAG = {"ti": "TI", "edificio": "Instalaciones", "otro": "General"}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def add_business_days(start: datetime, days: int) -> datetime:
    current = as_utc(start)
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def auto_close_at(ticket: Ticket) -> datetime | None:
    if ticket.status != "resuelto" or ticket.resolved_at is None:
        return None
    return add_business_days(ticket.resolved_at, settings.auto_close_business_days)


def reopen_deadline(ticket: Ticket) -> datetime | None:
    if ticket.status == "resuelto":
        return auto_close_at(ticket)
    if ticket.status == "cerrado" and ticket.closed_at is not None:
        return as_utc(ticket.closed_at) + timedelta(days=settings.reopen_window_days)
    return None


def can_reopen(ticket: Ticket) -> bool:
    deadline = reopen_deadline(ticket)
    return deadline is not None and deadline > now_utc()


def sla_due(priority: str, start: datetime) -> datetime:
    return as_utc(start) + timedelta(hours=SLA_HOURS.get(priority, 24))


def add_event(db: Session, ticket: Ticket, *, kind: str, author: str, text: str,
              author_id=None, internal: bool = False) -> TicketEvent:
    event = TicketEvent(ticket_id=ticket.id, kind=kind, author_name=author, author_id=author_id,
                        text=text, internal=internal, created_at=now_utc())
    db.add(event)
    ticket.events.append(event)
    ticket.updated_at = event.created_at
    return event


def notify(db: Session, ticket: Ticket, *, type_: str, title: str, body: str, quote: str | None = None) -> None:
    """Aviso al empleado que levantó el ticket (FR-14)."""
    db.add(Notification(
        user_id=ticket.requester_id, type=type_,
        tag=f"{CATEGORY_TAG.get(ticket.category, 'General')}{' / ' + ticket.subcategory if ticket.subcategory else ''}"[:80],
        title=title[:200], ticket_code=ticket.code, body=body, quote=(quote or None) and quote[:300],
        domain=ticket.category if ticket.category in ("ti", "edificio") else None,
    ))


def transition(db: Session, ticket: Ticket, new_status: str, *, actor_name: str, actor_kind: str,
               actor_id=None, reason: str | None = None, notify_requester: bool = True) -> None:
    current = ticket.status
    if new_status not in TRANSITIONS.get(current, set()):
        raise HTTPException(409, f"Transition {current} -> {new_status} is not allowed")
    ticket.status = new_status
    now = now_utc()
    if new_status == "resuelto":
        ticket.resolved_at = now
    if new_status == "cerrado":
        ticket.closed_at = now
    if new_status == "en_proceso" and current in ("resuelto", "cerrado"):
        ticket.resolved_at = None
        ticket.closed_at = None
        ticket.closed_by = None
        ticket.reopen_count += 1
    if new_status != "en_espera_usuario":
        ticket.pending_action = None
    if new_status in ("en_proceso", "asignado") and current in ("nuevo", "escalado", "resuelto", "cerrado"):
        ticket.sla_due_at = sla_due(ticket.priority, now)
    text = f"Estado: {STATUS_LABEL[current]} → {STATUS_LABEL[new_status]}" + (f" · {reason}" if reason else "")
    add_event(db, ticket, kind="sistema", author=f"Sistema · {actor_name}", text=text, author_id=actor_id)
    if notify_requester and actor_kind != "empleado":
        type_ = "resuelto" if new_status == "resuelto" else "estado"
        notify(db, ticket, type_=type_, title=f"Tu ticket #{ticket.code} pasó a {STATUS_LABEL[new_status]}",
               body=reason or "Revisa el detalle del ticket para más información.")


def apply_auto_close(db: Session, ticket: Ticket) -> bool:
    """Cierra los tickets resueltos sin respuesta (se evalúa al leerlos)."""
    limit = auto_close_at(ticket)
    if limit is None or limit > now_utc():
        return False
    ticket.status = "cerrado"
    ticket.closed_at = limit
    ticket.closed_by = "automatico"
    add_event(db, ticket, kind="sistema", author="Registro del sistema",
              text=f"Cerrado automáticamente: no hubo respuesta en {settings.auto_close_business_days} días hábiles.")
    return True


def queue_position(db: Session, ticket: Ticket) -> int | None:
    """Posición estimada en la fila (Queue Position & Service ETA)."""
    if ticket.status not in ("nuevo", "asignado", "escalado"):
        return None
    rank = PRIORITY_RANK.get(ticket.priority, 2)
    waiting = db.scalars(select(Ticket).where(Ticket.status.in_(("nuevo", "asignado", "escalado")),
                                              Ticket.category == ticket.category)).all()
    ahead = [t for t in waiting if t.id != ticket.id and (
        PRIORITY_RANK.get(t.priority, 2) < rank
        or (PRIORITY_RANK.get(t.priority, 2) == rank and as_utc(t.created_at) < as_utc(ticket.created_at)))]
    return len(ahead) + 1


def pick_least_loaded(db: Session, agents) -> object | None:
    """Asignación automática: el agente activo con menos tickets abiertos (Agent Workload)."""
    if not agents:
        return None
    loads = dict(db.execute(
        select(Ticket.assignee_id, func.count(Ticket.id))
        .where(Ticket.status.in_(("asignado", "en_proceso", "en_espera_usuario")))
        .group_by(Ticket.assignee_id)).all())
    return sorted(agents, key=lambda a: (loads.get(a.id, 0), a.name))[0]
