"""Adjuntos de solicitudes y tickets (antes vivían en IndexedDB/memoria del navegador).

Los archivos se guardan en el volumen del servicio con un nombre aleatorio;
el nombre original solo se usa al descargar. Se validan extensión, tamaño y
cantidad máxima (mismas reglas que el frontend).
"""
import secrets
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from app.api.deps import CurrentUser, Db, parse_code
from app.api.requests import own_request
from app.api.tickets import visible_ticket
from app.core.config import settings
from app.models.tickets import Attachment, SupportRequest, Ticket, TicketEvent
from app.schemas.tickets import AttachmentOut
from app.services.serializers import attachment_out

router = APIRouter(prefix="/api/v1", tags=["Adjuntos"])
ALLOWED = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "pdf": "application/pdf",
           "txt": "text/plain", "log": "text/plain",
           "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def storage() -> Path:
    path = Path(settings.attachments_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


async def save_files(db, files: list[UploadFile], *, owner: dict, uploader: UUID, already: int) -> list[Attachment]:
    if already + len(files) > settings.max_files_per_item:
        raise HTTPException(413, f"Maximum {settings.max_files_per_item} files")
    limit = settings.max_file_mb * 1024 * 1024
    saved = []
    for upload in files:
        name = Path(upload.filename or "archivo").name[:200]
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if ext not in ALLOWED:
            raise HTTPException(422, f"File type not allowed: .{ext}")
        data = await upload.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"{name} exceeds {settings.max_file_mb} MB")
        key = secrets.token_hex(16)
        (storage() / key).write_bytes(data)
        attachment = Attachment(filename=name, mime_type=ALLOWED[ext], size_bytes=len(data), storage_key=key,
                                uploaded_by=uploader, **owner)
        db.add(attachment)
        saved.append(attachment)
    db.commit()
    return saved


@router.post("/solicitudes/{code}/adjuntos", response_model=list[AttachmentOut], status_code=201)
async def upload_to_request(code: str, db: Db, user: CurrentUser, files: list[UploadFile] = File(...)):
    request = own_request(db, user, code)
    count = db.scalar(select(func.count(Attachment.id)).where(Attachment.request_id == request.id)) or 0
    saved = await save_files(db, files, owner={"request_id": request.id}, uploader=user.id, already=count)
    return [attachment_out(a) for a in saved]


@router.post("/tickets/{code}/adjuntos", response_model=list[AttachmentOut], status_code=201)
async def upload_to_ticket(code: str, db: Db, user: CurrentUser, files: list[UploadFile] = File(...),
                           event_id: UUID | None = None):
    ticket = visible_ticket(db, user, code)
    if event_id is not None:
        event = db.get(TicketEvent, event_id)
        if event is None or event.ticket_id != ticket.id or (event.internal and user.role == "employee"):
            raise HTTPException(404, "Event not found")
    count = db.scalar(select(func.count(Attachment.id)).where(Attachment.ticket_id == ticket.id,
                                                              Attachment.event_id == event_id)) or 0
    saved = await save_files(db, files, owner={"ticket_id": ticket.id, "event_id": event_id},
                             uploader=user.id, already=count)
    return [attachment_out(a) for a in saved]


@router.get("/adjuntos/{attachment_id}")
def download(attachment_id: UUID, db: Db, user: CurrentUser):
    attachment = db.get(Attachment, attachment_id)
    if attachment is None:
        raise HTTPException(404, "Attachment not found")
    # Se reutilizan las mismas reglas de visibilidad de la solicitud o del ticket.
    if attachment.ticket_id is not None:
        ticket = db.get(Ticket, attachment.ticket_id)
        visible_ticket(db, user, ticket.code)
        if attachment.event_id and user.role == "employee":
            event = db.get(TicketEvent, attachment.event_id)
            if event is not None and event.internal:
                raise HTTPException(404, "Attachment not found")
    elif attachment.request_id is not None:
        request = db.get(SupportRequest, attachment.request_id)
        if user.role == "employee":
            own_request(db, user, request.code)
    path = storage() / attachment.storage_key
    if not path.exists():
        raise HTTPException(404, "Attachment content missing")
    return FileResponse(path, media_type=attachment.mime_type, filename=attachment.filename)
