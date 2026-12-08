"""Tickets: vista del empleado y consola de soporte (agentes y supervisores)."""
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import KIND_BY_ROLE, CurrentUser, Db, Employee, Identity, KbAi, Staff, Supervisor, Token, parse_code
from app.core.clients import Principal
from app.models.tickets import TICKET_OFFSET, Ticket, TicketEvent
from app.schemas.tickets import (
    AgentOut, AssignIn, CommentEdit, CommentIn, EscalateToSupervisorIn, InfoRequestIn, RateIn, ReasonIn,
    ResolveIn, StatusIn, TicketCreate, TicketOut, TicketUpdate,
)
from app.services.lifecycle import (
    PRIORITY_RANK, add_event, apply_auto_close, as_utc, can_reopen, notify, now_utc, pick_least_loaded,
    sla_due, transition,
)
from app.services.serializers import ticket_out

router = APIRouter(prefix="/api/v1/tickets", tags=["Tickets"])
EDIT_WINDOW = timedelta(minutes=15)


def visible_ticket(db, user: Principal, code: str, *, for_update: bool = False) -> Ticket:
    query = select(Ticket).where(Ticket.id == parse_code(code, "TK", TICKET_OFFSET))
    ticket = db.scalar(query.with_for_update() if for_update else query)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")
    if user.role == "employee" and ticket.requester_id != user.id:
        raise HTTPException(404, "Ticket not found")
    if user.role == "support_agent" and ticket.assignee_id != user.id:
        raise HTTPException(404, "Ticket not found")
    if apply_auto_close(db, ticket):
        db.commit()
    return ticket


def out(db, ticket: Ticket, user: Principal) -> TicketOut:
    return ticket_out(db, ticket, viewer_role=user.role)


# ---------------- Consulta ----------------

@router.get("", response_model=list[TicketOut])
def list_tickets(db: Db, user: CurrentUser):
    """Empleado: sus tickets · agente: los asignados a él · supervisor: todos."""
    query = select(Ticket)
    if user.role == "employee":
        query = query.where(Ticket.requester_id == user.id)
    elif user.role == "support_agent":
        query = query.where(Ticket.assignee_id == user.id)
    tickets = db.scalars(query.order_by(Ticket.updated_at.desc())).all()
    if any([apply_auto_close(db, t) for t in tickets]):
        db.commit()
    if user.role != "employee":
        tickets = sorted(tickets, key=lambda t: (t.status in ("resuelto", "cerrado", "cancelado"),
                                                 PRIORITY_RANK.get(t.priority, 2), as_utc(t.created_at)))
    return [out(db, t, user) for t in tickets]


@router.get("/agentes", response_model=list[AgentOut])
def list_agents(db: Db, supervisor: Supervisor, identity: Identity):
    """Agentes disponibles con su carga actual (datos de identity + carga de tickets)."""
    loads = dict(db.execute(select(Ticket.assignee_id, func.count(Ticket.id))
                            .where(Ticket.status.in_(("asignado", "en_proceso", "en_espera_usuario")))
                            .group_by(Ticket.assignee_id)).all())
    return [AgentOut(id=a.id, name=a.name, email=a.email, open_tickets=loads.get(a.id, 0))
            for a in identity.list_agents()]


@router.get("/estadisticas")
def ticket_stats(db: Db, supervisor: Supervisor):
    """Indicadores para el dashboard del supervisor (solo datos de este servicio)."""
    from app.models.tickets import SupportRequest
    from app.services.lifecycle import OPEN_STATUSES

    tickets = db.scalars(select(Ticket)).all()
    now = now_utc()

    def count_by(attr: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for t in tickets:
            key = getattr(t, attr) or "sin dato"
            out[key] = out.get(key, 0) + 1
        return out

    open_tickets = [t for t in tickets if t.status in OPEN_STATUSES]
    resolved = [t for t in tickets if t.resolved_at is not None]
    hours = [(as_utc(t.resolved_at) - as_utc(t.created_at)).total_seconds() / 3600 for t in resolved]
    ratings = [t.rating for t in tickets if t.rating]
    since = now - timedelta(days=14)
    by_day: dict[str, dict] = {}
    for t in tickets:
        if as_utc(t.created_at) >= since:
            key = as_utc(t.created_at).date().isoformat()
            by_day.setdefault(key, {"day": key, "created": 0, "resolved": 0})["created"] += 1
        if t.resolved_at and as_utc(t.resolved_at) >= since:
            key = as_utc(t.resolved_at).date().isoformat()
            by_day.setdefault(key, {"day": key, "created": 0, "resolved": 0})["resolved"] += 1
    agents: dict[str, dict] = {}
    for t in tickets:
        if t.assignee_name:
            a = agents.setdefault(t.assignee_name, {"name": t.assignee_name, "open": 0, "resolved": 0})
            a["open" if t.status in OPEN_STATUSES else "resolved"] += 1 if t.status not in ("cancelado",) else 0
    requests = db.execute(select(SupportRequest.status, func.count()).group_by(SupportRequest.status)).all()
    req = dict(requests)
    total_requests = sum(req.values())
    return {
        "total": len(tickets),
        "open": len(open_tickets),
        "sla_breached": sum(1 for t in open_tickets if t.sla_due_at and as_utc(t.sla_due_at) < now),
        "by_status": count_by("status"),
        "by_priority": count_by("priority"),
        "by_category": count_by("category"),
        "avg_resolution_hours": round(sum(hours) / len(hours), 2) if hours else None,
        "avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "by_day": [by_day[k] for k in sorted(by_day)],
        "agents": sorted(agents.values(), key=lambda a: -a["open"]),
        "requests": {
            "total": total_requests,
            "self_service_resolved": req.get("resuelta_autoservicio", 0),
            "escalated": req.get("escalada", 0),
            "self_service_rate": round(req.get("resuelta_autoservicio", 0) / total_requests, 3) if total_requests else None,
        },
    }


@router.get("/{code}", response_model=TicketOut)
def get_ticket(code: str, db: Db, user: CurrentUser):
    return out(db, visible_ticket(db, user, code), user)


# ---------------- Soporte ----------------

@router.post("", response_model=TicketOut, status_code=201)
def create_ticket(payload: TicketCreate, db: Db, staff: Staff, identity: Identity):
    """Registro directo por soporte (reporte telefónico o presencial). Queda asignado a quien lo registra
    si es agente; si lo registra un supervisor, se asigna al agente con menos carga."""
    now = now_utc()
    ticket = Ticket(
        requester_id=staff.id, requester_name=payload.requester_name.strip(), title=payload.title.strip(),
        description=payload.description.strip(), category=payload.category, subcategory=payload.subcategory,
        location=payload.location, type=payload.type, priority=payload.priority, status="nuevo",
        answers=[a.model_dump() for a in payload.answers], sla_due_at=sla_due(payload.priority, now),
        created_at=now, updated_at=now,
    )
    db.add(ticket)
    db.flush()
    add_event(db, ticket, kind="sistema", author="Registro del sistema",
              text=f"Ticket registrado por {staff.name} a nombre de {ticket.requester_name}.")
    agent = staff if staff.role == "support_agent" else pick_least_loaded(db, identity.list_agents())
    if agent:
        ticket.status, ticket.assignee_id, ticket.assignee_name = "asignado", agent.id, agent.name
        add_event(db, ticket, kind="sistema", author="Registro del sistema", text=f"Asignado a {agent.name}.")
    db.commit()
    identity.audit(actor_id=staff.id, action="ticket.created", target=ticket.code)
    return out(db, ticket, staff)


@router.patch("/{code}", response_model=TicketOut)
def update_classification(code: str, payload: TicketUpdate, db: Db, staff: Staff):
    ticket = visible_ticket(db, staff, code, for_update=True)
    changes = []
    for field in ("category", "subcategory", "type", "priority"):
        value = getattr(payload, field)
        if value is not None and value != getattr(ticket, field):
            changes.append(f"{field}: {getattr(ticket, field) or '—'} → {value}")
            setattr(ticket, field, value)
    if payload.answers is not None:
        answers = [a.model_dump() for a in payload.answers]
        if answers != list(ticket.answers or []):
            ticket.answers = answers
            changes.append("respuestas del formulario actualizadas")
    if not changes:
        raise HTTPException(422, "No changes provided")
    if payload.priority is not None and ticket.status in ("nuevo", "asignado", "en_proceso", "en_espera_usuario"):
        ticket.sla_due_at = sla_due(ticket.priority, now_utc())
    add_event(db, ticket, kind="sistema", author=f"Sistema · {staff.name}",
              text="Clasificación actualizada: " + "; ".join(changes), author_id=staff.id)
    db.commit()
    return out(db, ticket, staff)


@router.post("/{code}/asignar", response_model=TicketOut)
def assign(code: str, payload: AssignIn, db: Db, supervisor: Supervisor, identity: Identity):
    ticket = visible_ticket(db, supervisor, code, for_update=True)
    agent = identity.get_user(payload.agent_id)  # identity confirma que el agente existe y está activo
    if agent is None:
        raise HTTPException(422, "Agent not found or inactive")
    previous = ticket.assignee_name
    ticket.assignee_id, ticket.assignee_name = agent.id, agent.name
    if ticket.status in ("nuevo", "escalado"):
        transition(db, ticket, "asignado", actor_name=supervisor.name, actor_kind="supervisor",
                   actor_id=supervisor.id, reason=f"Asignado a {agent.name}")
    else:
        add_event(db, ticket, kind="sistema", author=f"Sistema · {supervisor.name}", author_id=supervisor.id,
                  text=f"Reasignado de {previous or 'sin asignar'} a {agent.name}.")
    db.commit()
    identity.audit(actor_id=supervisor.id, action="ticket.assigned", target=f"{ticket.code}->{agent.id}")
    return out(db, ticket, supervisor)


@router.post("/{code}/estado", response_model=TicketOut)
def change_status(code: str, payload: StatusIn, db: Db, staff: Staff):
    """Cambios de estado de soporte (p. ej. iniciar o retomar la atención)."""
    if payload.status in ("cerrado", "cancelado", "resuelto", "en_espera_usuario", "escalado"):
        raise HTTPException(422, "Use the dedicated endpoint for this action")
    ticket = visible_ticket(db, staff, code, for_update=True)
    transition(db, ticket, payload.status, actor_name=staff.name, actor_kind=KIND_BY_ROLE[staff.role],
               actor_id=staff.id, reason=payload.reason)
    db.commit()
    return out(db, ticket, staff)


@router.post("/{code}/solicitar-info", response_model=TicketOut)
def request_info(code: str, payload: InfoRequestIn, db: Db, staff: Staff):
    ticket = visible_ticket(db, staff, code, for_update=True)
    transition(db, ticket, "en_espera_usuario", actor_name=staff.name, actor_kind=KIND_BY_ROLE[staff.role],
               actor_id=staff.id, reason="Pendiente de respuesta del solicitante", notify_requester=False)
    ticket.pending_action = payload.message.strip()
    add_event(db, ticket, kind=KIND_BY_ROLE[staff.role], author=staff.name, author_id=staff.id,
              text=payload.message.strip())
    notify(db, ticket, type_="respuesta", title=f"{staff.name} necesita información para tu ticket #{ticket.code}",
           body="Responde desde el detalle del ticket para que continúe la atención.", quote=payload.message.strip())
    db.commit()
    return out(db, ticket, staff)


@router.post("/{code}/resolver", response_model=TicketOut)
def resolve(code: str, payload: ResolveIn, db: Db, staff: Staff, kbai: KbAi, token: Token, identity: Identity):
    ticket = visible_ticket(db, staff, code, for_update=True)
    transition(db, ticket, "resuelto", actor_name=staff.name, actor_kind=KIND_BY_ROLE[staff.role],
               actor_id=staff.id, reason="Solución registrada; pendiente de confirmación del solicitante")
    ticket.resolution_text, ticket.resolved_by_name = payload.solution.strip(), staff.name
    add_event(db, ticket, kind=KIND_BY_ROLE[staff.role], author=staff.name, author_id=staff.id,
              text=f"Solución registrada: {payload.solution.strip()}")
    db.commit()
    if payload.save_knowledge:
        # Llamada a kb-ai: la solución se vuelve un BORRADOR que un supervisor debe autorizar.
        category = {"ti": "Tecnología / TI", "edificio": "Instalaciones y Mantenimiento"}.get(ticket.category, "General")
        draft = kbai.create_draft(
            user_token=token, title=f"Solución: {ticket.title}", category=category, subcategory=ticket.subcategory,
            source_ticket=ticket.code,
            content_md=(f"## Problema\n{ticket.description}\n\n## Solución aplicada\n{payload.solution.strip()}\n\n"
                        f"## Origen\nTicket {ticket.code}, resuelto por {staff.name}."))
        note = (f"Borrador de conocimiento {draft['id']} creado; pendiente de autorización del supervisor."
                if draft else "No se pudo crear el borrador de conocimiento (servicio kb-ai no disponible).")
        if draft:
            ticket.kb_draft_id = draft["id"]
        add_event(db, ticket, kind="sistema", author="Registro del sistema", text=note, internal=True)
        db.commit()
    identity.audit(actor_id=staff.id, action="ticket.resolved", target=ticket.code)
    return out(db, ticket, staff)


@router.post("/{code}/escalar", response_model=TicketOut)
def escalate_to_supervisor(code: str, payload: EscalateToSupervisorIn, db: Db, staff: Staff):
    ticket = visible_ticket(db, staff, code, for_update=True)
    reason = payload.reason + (f" · {payload.comment.strip()}" if payload.comment and payload.comment.strip() else "")
    transition(db, ticket, "escalado", actor_name=staff.name, actor_kind=KIND_BY_ROLE[staff.role],
               actor_id=staff.id, reason=reason, notify_requester=False)
    add_event(db, ticket, kind=KIND_BY_ROLE[staff.role], author=staff.name, author_id=staff.id,
              text=f"Escalado al supervisor: {reason}", internal=True)
    db.commit()
    return out(db, ticket, staff)


@router.get("/{code}/sugerencias")
def ticket_suggestions(code: str, db: Db, staff: Staff, kbai: KbAi, token: Token):
    """Asistente de IA dentro del ticket: tickets → kb-ai (llamada HTTP con el token del agente)."""
    ticket = visible_ticket(db, staff, code)
    question = " ".join(filter(None, [ticket.title, f"Tipo: {ticket.subcategory}." if ticket.subcategory else None,
                                      ticket.description]))
    return kbai.suggest(user_token=token, question=" ".join(question.split())[:500])


# ---------------- Conversación y notas ----------------

@router.post("/{code}/comentarios", response_model=TicketOut, status_code=201)
def add_comment(code: str, payload: CommentIn, db: Db, user: CurrentUser):
    ticket = visible_ticket(db, user, code, for_update=True)
    if ticket.status == "cancelado":
        raise HTTPException(409, "Ticket is cancelled")
    if payload.internal and user.role == "employee":
        raise HTTPException(403, "Employees cannot write internal notes")
    add_event(db, ticket, kind=KIND_BY_ROLE[user.role], author=user.name, author_id=user.id,
              text=payload.text.strip(), internal=payload.internal)
    if user.role == "employee" and ticket.status == "en_espera_usuario":
        # FR-15: si el técnico esperaba la respuesta, el ticket regresa a "En proceso".
        transition(db, ticket, "en_proceso", actor_name=user.name, actor_kind="empleado", actor_id=user.id,
                   reason="El solicitante respondió")
    elif user.role != "employee" and not payload.internal:
        notify(db, ticket, type_="respuesta", title=f"{user.name} respondió tu ticket #{ticket.code}",
               body="Hay un nuevo mensaje en la conversación.", quote=payload.text.strip())
    db.commit()
    return out(db, ticket, user)


def _own_recent_note(db, ticket: Ticket, event_id: UUID, user: Principal) -> TicketEvent:
    event = db.get(TicketEvent, event_id)
    if event is None or event.ticket_id != ticket.id or not event.internal:
        raise HTTPException(404, "Note not found")
    if event.author_id != user.id or now_utc() - as_utc(event.created_at) > EDIT_WINDOW:
        raise HTTPException(403, "Notes can only be edited by their author within 15 minutes")
    return event


@router.patch("/{code}/comentarios/{event_id}", response_model=TicketOut)
def edit_note(code: str, event_id: UUID, payload: CommentEdit, db: Db, staff: Staff):
    ticket = visible_ticket(db, staff, code)
    event = _own_recent_note(db, ticket, event_id, staff)
    event.text, event.edited_at = payload.text.strip(), now_utc()
    db.commit()
    return out(db, ticket, staff)


@router.delete("/{code}/comentarios/{event_id}", response_model=TicketOut)
def delete_note(code: str, event_id: UUID, db: Db, staff: Staff):
    ticket = visible_ticket(db, staff, code)
    event = _own_recent_note(db, ticket, event_id, staff)
    ticket.events.remove(event)
    db.delete(event)
    db.commit()
    db.refresh(ticket)
    return out(db, ticket, staff)


# ---------------- Acciones del empleado ----------------

@router.post("/{code}/confirmar", response_model=TicketOut)
def confirm(code: str, db: Db, user: Employee):
    """FR-15: el empleado confirma que quedó resuelto → Cerrado."""
    ticket = visible_ticket(db, user, code, for_update=True)
    transition(db, ticket, "cerrado", actor_name=user.name, actor_kind="empleado", actor_id=user.id)
    ticket.closed_by = "empleado"
    add_event(db, ticket, kind="empleado", author=user.name, author_id=user.id,
              text="Confirmé que el problema quedó resuelto.")
    db.commit()
    return out(db, ticket, user)


@router.post("/{code}/reabrir", response_model=TicketOut)
def reopen(code: str, payload: ReasonIn, db: Db, user: Employee):
    """FR-15/FR-17: reabrir desde Resuelto o desde Cerrado dentro de 10 días; regresa al mismo técnico."""
    ticket = visible_ticket(db, user, code, for_update=True)
    if not can_reopen(ticket):
        raise HTTPException(409, "This ticket can no longer be reopened")
    if len(payload.reason.strip()) < 5:
        raise HTTPException(422, "A reason is required to reopen")
    add_event(db, ticket, kind="empleado", author=user.name, author_id=user.id,
              text=f"Reabrí el ticket: {payload.reason.strip()}")
    transition(db, ticket, "en_proceso", actor_name=user.name, actor_kind="empleado", actor_id=user.id,
               reason=f"Ticket reabierto y regresado a {ticket.assignee_name or 'la fila de atención'}")
    db.commit()
    return out(db, ticket, user)


@router.post("/{code}/calificar", response_model=TicketOut)
def rate(code: str, payload: RateIn, db: Db, user: Employee):
    ticket = visible_ticket(db, user, code, for_update=True)
    if ticket.status not in ("resuelto", "cerrado"):
        raise HTTPException(409, "Only resolved tickets can be rated")
    if ticket.rating is not None:
        raise HTTPException(409, "Ticket already rated")
    ticket.rating, ticket.rating_comment = payload.rating, payload.comment.strip()
    db.commit()
    return out(db, ticket, user)


@router.post("/{code}/cancelar", response_model=TicketOut)
def cancel(code: str, payload: ReasonIn, db: Db, user: Employee):
    ticket = visible_ticket(db, user, code, for_update=True)
    reason = payload.reason.strip()
    transition(db, ticket, "cancelado", actor_name=user.name, actor_kind="empleado", actor_id=user.id,
               reason=reason or None)
    add_event(db, ticket, kind="empleado", author=user.name, author_id=user.id,
              text=f"Cancelé el ticket{': ' + reason if reason else '.'}")
    db.commit()
    return out(db, ticket, user)
