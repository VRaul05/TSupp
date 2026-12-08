"""Solicitudes del empleado: autoservicio con IA y escalamiento a ticket (FR-06 a FR-09)."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Employee, Identity, parse_code
from app.models.tickets import REQUEST_OFFSET, SupportRequest, Ticket
from app.schemas.tickets import EscalateIn, FeedbackIn, RequestCreate, RequestOut, TicketOut
from app.services.lifecycle import PRIORITY_FROM_IMPACT, add_event, notify, now_utc, pick_least_loaded, sla_due
from app.services.serializers import request_out, ticket_out

router = APIRouter(prefix="/api/v1/solicitudes", tags=["Solicitudes (empleado)"])


def own_request(db, user, code: str) -> SupportRequest:
    request = db.get(SupportRequest, parse_code(code, "INC", REQUEST_OFFSET))
    if request is None or request.requester_id != user.id:
        raise HTTPException(404, "Request not found")
    return request


@router.post("", response_model=RequestOut, status_code=201, response_model_by_alias=True)
def create_request(payload: RequestCreate, db: Db, user: Employee):
    request = SupportRequest(requester_id=user.id, requester_name=user.name,
                             **payload.model_dump(exclude_none=False))
    request.title, request.description = payload.title.strip(), payload.description.strip()
    db.add(request)
    db.commit()
    db.refresh(request)
    return request_out(db, request)


@router.get("", response_model=list[RequestOut])
def my_requests(db: Db, user: CurrentUser):
    rows = db.scalars(select(SupportRequest).where(SupportRequest.requester_id == user.id)
                      .order_by(SupportRequest.created_at.desc())).all()
    return [request_out(db, r) for r in rows]


@router.get("/{code}", response_model=RequestOut)
def get_request(code: str, db: Db, user: CurrentUser):
    return request_out(db, own_request(db, user, code))


@router.post("/{code}/resuelta", response_model=RequestOut)
def mark_resolved(code: str, db: Db, user: Employee):
    """FR-07/FR-08: el empleado indica que una sugerencia lo resolvió."""
    request = own_request(db, user, code)
    if request.status != "autoservicio":
        raise HTTPException(409, "Request is no longer in self-service")
    request.status, request.resolved_at = "resuelta_autoservicio", now_utc()
    db.commit()
    return request_out(db, request)


@router.post("/{code}/feedback", response_model=RequestOut)
def send_feedback(code: str, payload: FeedbackIn, db: Db, user: Employee):
    request = own_request(db, user, code)
    request.feedback = payload.model_dump()
    db.commit()
    return request_out(db, request)


@router.post("/{code}/escalar", response_model=TicketOut, status_code=201)
def escalate(code: str, payload: EscalateIn, db: Db, user: Employee, identity: Identity):
    """FR-09: no se resolvió → se crea el ticket con todo el contexto y se asigna automáticamente."""
    request = own_request(db, user, code)
    if request.ticket_id:  # idempotente: no crea dos tickets si se presiona dos veces
        existing = db.get(Ticket, request.ticket_id)
        return ticket_out(db, existing, viewer_role=user.role)
    if request.status != "autoservicio":
        raise HTTPException(409, "Request was already resolved")

    priority = PRIORITY_FROM_IMPACT.get(request.impact or "", "media")
    now = now_utc()
    ticket = Ticket(
        request_id=request.id, requester_id=user.id, requester_name=user.name, requester_email=user.email,
        title=request.title, description=request.description, category=request.category,
        subcategory=request.subcategory, location=request.location, impact=request.impact,
        inventory_tag=request.inventory_tag, type="incidente", priority=priority, status="nuevo",
        attempted_steps=payload.attempted_steps, suggestion_ids=payload.suggestion_ids,
        sla_due_at=sla_due(priority, now), created_at=now, updated_at=now,
    )
    db.add(ticket)
    db.flush()
    # Los adjuntos de la solicitud acompañan al ticket.
    from app.models.tickets import Attachment
    for attachment in db.scalars(select(Attachment).where(Attachment.request_id == request.id)).all():
        attachment.ticket_id = ticket.id
    files = len(db.scalars(select(Attachment.id).where(Attachment.request_id == request.id)).all())
    add_event(db, ticket, kind="sistema", author="Registro del sistema",
              text=(f"Ticket creado a partir de la solicitud {request.code} con {files} "
                    f"{'archivo adjunto' if files == 1 else 'archivos adjuntos'} y {payload.attempted_steps} "
                    f"{'sugerencia intentada' if payload.attempted_steps == 1 else 'sugerencias intentadas'}."))
    add_event(db, ticket, kind="empleado", author=user.name, author_id=user.id, text=request.description)

    # Asignación automática al agente con menos carga (llamada a identity).
    try:
        agent = pick_least_loaded(db, identity.list_agents())
    except HTTPException:
        agent = None  # si identity no responde, el ticket queda "nuevo" para el supervisor
    if agent:
        ticket.status, ticket.assignee_id, ticket.assignee_name = "asignado", agent.id, agent.name
        add_event(db, ticket, kind="sistema", author="Registro del sistema",
                  text=f"Asignado automáticamente a {agent.name} (menor carga de trabajo).")
    request.status, request.ticket_id = "escalada", ticket.id
    notify(db, ticket, type_="estado", title=f"Tu ticket #{ticket.code} fue recibido",
           body=f"Prioridad {priority}. {'Ya tiene técnico asignado.' if agent else 'Pronto se asignará un técnico.'}")
    db.commit()
    db.refresh(ticket)
    identity.audit(actor_id=user.id, action="ticket.created", target=ticket.code)
    return ticket_out(db, ticket, viewer_role=user.role)
