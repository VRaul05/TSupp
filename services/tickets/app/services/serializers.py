"""Convierte modelos de base de datos en los contratos de salida."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tickets import Attachment, SupportRequest, Ticket, TICKET_OFFSET
from app.schemas.tickets import (
    AttachmentOut, EventOut, FeedbackIn, PersonOut, RatingOut, RequestOut, ResolutionOut, TicketOut,
)
from app.services.lifecycle import ESTIMATES, STATUS_LABEL, auto_close_at, can_reopen, queue_position

TEAM_BY_CATEGORY = {"ti": "Soporte de TI", "edificio": "Mantenimiento", "otro": "Mesa de servicio"}


def attachment_out(a: Attachment) -> AttachmentOut:
    return AttachmentOut(id=a.id, name=a.filename, size=a.size_bytes, type=a.mime_type,
                         url=f"/api/v1/adjuntos/{a.id}")


def request_out(db: Session, r: SupportRequest) -> RequestOut:
    files = db.scalars(select(Attachment).where(Attachment.request_id == r.id).order_by(Attachment.created_at)).all()
    return RequestOut(
        id=r.code, category=r.category, subcategory=r.subcategory, since=r.since, scope=r.scope,
        error_message=r.error_message, location=r.location, impact=r.impact, inventory_tag=r.inventory_tag,
        title=r.title, description=r.description, attachments=[attachment_out(a) for a in files],
        status=r.status, created_at=r.created_at, resolved_at=r.resolved_at,
        ticket_id=f"TK-{r.ticket_id + TICKET_OFFSET}" if r.ticket_id else None,
        feedback=FeedbackIn(**r.feedback) if r.feedback else None,
    )


def ticket_out(db: Session, t: Ticket, *, viewer_role: str) -> TicketOut:
    files = db.scalars(select(Attachment).where(Attachment.ticket_id == t.id).order_by(Attachment.created_at)).all()
    by_event: dict = {}
    for a in files:
        by_event.setdefault(a.event_id, []).append(attachment_out(a))
    staff = viewer_role != "employee"
    events = [
        EventOut(id=e.id, kind=e.kind, author=e.author_name, author_id=e.author_id, text=e.text, at=e.created_at,
                 internal=e.internal, edited_at=e.edited_at, attachments=by_event.get(e.id, []))
        for e in t.events if staff or not e.internal
    ]
    team = TEAM_BY_CATEGORY.get(t.category, "Mesa de servicio")
    resolution = None
    if t.resolution_text and t.resolved_at:
        resolution = ResolutionOut(technician=t.resolved_by_name or (t.assignee_name or "Soporte"), team=team,
                                   at=t.resolved_at, text=t.resolution_text, attachments=[])
    request_code = f"INC-{t.request_id + 4820}" if t.request_id else None
    return TicketOut(
        id=t.code, request_id=request_code, title=t.title, description=t.description, category=t.category,
        subcategory=t.subcategory, location=t.location, impact=t.impact, inventory_tag=t.inventory_tag,
        type=t.type, priority=t.priority, status=t.status, status_label=STATUS_LABEL[t.status],
        created_at=t.created_at, updated_at=t.updated_at, queue_position=queue_position(db, t),
        estimated_response=ESTIMATES.get(t.category, ESTIMATES["otro"]), sla_due_at=t.sla_due_at,
        requester=PersonOut(id=t.requester_id, name=t.requester_name, email=t.requester_email if staff else None),
        technician=PersonOut(id=t.assignee_id, name=t.assignee_name, team=team) if t.assignee_name else None,
        pending_action=t.pending_action, attachments=by_event.get(None, []), attempted_steps=t.attempted_steps,
        suggestion_ids=list(t.suggestion_ids or []), answers=list(t.answers or []), events=events,
        resolution=resolution, resolved_at=t.resolved_at, closed_at=t.closed_at, closed_by=t.closed_by,
        service_rating=RatingOut(rating=t.rating, comment=t.rating_comment or "") if t.rating else None,
        reopen_count=t.reopen_count, can_reopen=can_reopen(t), auto_close_at=auto_close_at(t),
        kb_draft_id=t.kb_draft_id if staff else None,
    )
