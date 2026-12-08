"""Base de conocimiento: lectura con RBAC, borradores versionados y autorización.

- Los empleados solo ven la versión AUTORIZADA de documentos permitidos para su rol.
- Agentes y supervisores pueden crear borradores y nuevas versiones.
- Solo un supervisor autoriza; los vectores (embeddings) existen solo tras autorizar.
- Cada autorización/revocación se audita en identity (llamada HTTP entre servicios).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text

from app.api.deps import CurrentUser, Db, get_identity, require_roles
from app.core.config import settings
from app.core.identity_client import Principal
from app.models.kb import KbChunk, KbDocument, KbDocumentVersion
from app.models.ai import AiInvocation
from app.services.file_import import FileImportError, extract_markdown
from app.services.kb_processing import ROLE_MAP, embed_texts, split_version

router = APIRouter(prefix="/api/v1/kb", tags=["Base de conocimiento"])
Supervisor = Annotated[Principal, Depends(require_roles("supervisor"))]
Staff = Annotated[Principal, Depends(require_roles("supervisor", "support_agent"))]


def _excerpt(content_md: str, size: int = 220) -> str:
    plain = re.sub(r"[#>*_`|\-]+", " ", content_md)
    plain = re.sub(r"\s+", " ", plain).strip()
    return plain if len(plain) <= size else plain[: size - 1] + "…"


def _overview(doc: KbDocument, version: KbDocumentVersion) -> dict:
    return {
        "id": doc.id,
        "title": version.title,
        "category": version.category,
        "subcategory": version.subcategory,
        "status": doc.status,
        "current_version": doc.current_version,
        "authorized_version": doc.authorized_version,
        "displayed_version": version.version_no,
        "roles_allowed": version.roles_allowed,
        "source_file": version.source_file,
        "source_revision": version.source_revision,
        "source_review_date": version.source_review_date,
        "approved_at": version.approved_at,
        "approved_by_name": version.approved_by_name,
        "created_at": version.created_at,
        "created_by_name": version.created_by_name,
        "change_note": version.change_note,
        "updated_at": doc.updated_at,
        "excerpt": _excerpt(version.content_md),
    }


@router.get("/documentos")
def list_documents(db: Db, user: CurrentUser):
    role = ROLE_MAP.get(user.role)
    if role is None:
        raise HTTPException(403, "Invalid role")
    docs = db.scalars(select(KbDocument).order_by(KbDocument.id)).all()
    result = []
    for doc in docs:
        # Los empleados nunca ven borradores ni sus metadatos.
        version_no = doc.authorized_version if user.role == "employee" else doc.current_version
        if version_no is None or (user.role == "employee" and doc.status != "authorized"):
            continue
        version = db.get(KbDocumentVersion, (doc.id, version_no))
        if version is None:
            continue
        if user.role == "employee" and role not in version.roles_allowed:
            continue
        result.append(_overview(doc, version))
    return result


@router.get("/documentos/{document_id}/versiones")
def list_versions(document_id: str, db: Db, staff: Staff):
    doc = db.get(KbDocument, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    versions = db.scalars(select(KbDocumentVersion).where(KbDocumentVersion.document_id == document_id)
                          .order_by(KbDocumentVersion.version_no.desc())).all()
    return [{**_overview(doc, v), "content_md": v.content_md} for v in versions]


@router.get("/documentos/{document_id}/versiones/{version_no}")
def get_document_version(document_id: str, version_no: int, db: Db, user: CurrentUser):
    doc = db.get(KbDocument, document_id)
    version = db.get(KbDocumentVersion, (document_id, version_no))
    if doc is None or version is None:
        raise HTTPException(404, "Document not found")
    role = ROLE_MAP.get(user.role)
    if role is None:
        raise HTTPException(403, "Invalid role")
    # El camino del empleado se limita exactamente a la revisión autorizada.
    if user.role == "employee" and not (
        doc.status == "authorized" and doc.authorized_version == version_no
        and version.approved_at is not None and role in version.roles_allowed
    ):
        raise HTTPException(404, "Document not found")
    return {**_overview(doc, version), "content_md": version.content_md}


# ---------------- Borradores (antes vivían en localStorage del portal de soporte) ----------------

RoleName = Literal["empleado", "agente", "supervisor"]


class DraftCreate(BaseModel):
    title: str = Field(min_length=5, max_length=300)
    category: str = Field(min_length=2, max_length=60)
    subcategory: str | None = Field(default=None, max_length=200)
    roles_allowed: list[RoleName] = Field(default_factory=lambda: ["empleado", "agente", "supervisor"], min_length=1)
    content_md: str = Field(min_length=20, max_length=60000)
    change_note: str | None = Field(default=None, max_length=500)
    source_ticket: str | None = Field(default=None, max_length=40)


class DraftUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=300)
    category: str | None = Field(default=None, min_length=2, max_length=60)
    subcategory: str | None = Field(default=None, max_length=200)
    roles_allowed: list[RoleName] | None = Field(default=None, min_length=1)
    content_md: str = Field(min_length=20, max_length=60000)
    change_note: str = Field(min_length=3, max_length=500)


def _new_document_id(db, title: str) -> str:
    slug = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().upper()
    slug = re.sub(r"[^A-Z0-9]+", "-", slug).strip("-")[:20] or "ARTICULO"
    count = db.scalar(select(func.count(KbDocument.id))) or 0
    candidate = f"KB-{count + 1:03d}-{slug}"
    while db.get(KbDocument, candidate) is not None:
        count += 1
        candidate = f"KB-{count + 1:03d}-{slug}"
    return candidate[:50]


@router.post("/documentos", status_code=201)
def create_draft(payload: DraftCreate, db: Db, staff: Staff, request: Request):
    doc_id = _new_document_id(db, payload.title)
    doc = KbDocument(id=doc_id, current_version=1, authorized_version=None, status="draft")
    db.add(doc)
    db.flush()
    note = payload.change_note or (f"Creado a partir del ticket {payload.source_ticket}" if payload.source_ticket else "Borrador inicial")
    version = KbDocumentVersion(
        document_id=doc_id, version_no=1, title=payload.title.strip(), kind="procedimiento",
        category=payload.category.strip(), subcategory=(payload.subcategory or "").strip() or None,
        roles_allowed=list(dict.fromkeys(payload.roles_allowed)), sensitivity="interna", language="es-MX",
        tags=[], content_md=payload.content_md.strip(), sha256=sha256(payload.content_md.encode()).hexdigest(),
        created_by=staff.id, created_by_name=staff.name, change_note=note,
    )
    db.add(version)
    db.commit()
    get_identity(request).audit(actor_id=staff.id, action="kb.draft_created", target=doc_id)
    db.refresh(doc)
    return {**_overview(doc, version), "content_md": version.content_md}


@router.post("/documentos/{document_id}/versiones", status_code=201)
def create_version(document_id: str, payload: DraftUpdate, db: Db, staff: Staff, request: Request):
    """Una nueva versión es un borrador: la versión autorizada anterior sigue vigente hasta autorizar."""
    doc = db.scalar(select(KbDocument).where(KbDocument.id == document_id).with_for_update())
    if doc is None:
        raise HTTPException(404, "Document not found")
    latest = db.get(KbDocumentVersion, (doc.id, doc.current_version))
    if latest is None:
        raise HTTPException(409, "Document version missing")
    content = payload.content_md.strip()
    digest = sha256(content.encode()).hexdigest()
    if digest == latest.sha256 and payload.title in (None, latest.title):
        raise HTTPException(409, "No changes to save")
    version = KbDocumentVersion(
        document_id=doc.id, version_no=doc.current_version + 1,
        title=(payload.title or latest.title).strip(), kind=latest.kind,
        category=(payload.category or latest.category).strip(),
        subcategory=latest.subcategory if payload.subcategory is None else (payload.subcategory.strip() or None),
        roles_allowed=list(dict.fromkeys(payload.roles_allowed or latest.roles_allowed)),
        sensitivity=latest.sensitivity, language=latest.language, tags=latest.tags,
        source_procedure=latest.source_procedure, source_revision=latest.source_revision,
        source_review_date=latest.source_review_date, source_file=latest.source_file,
        content_md=content, sha256=digest,
        created_by=staff.id, created_by_name=staff.name, change_note=payload.change_note.strip(),
    )
    db.add(version)
    doc.current_version = version.version_no
    if doc.status == "revoked":
        doc.status = "draft"
    doc.updated_at = datetime.now(timezone.utc)
    db.commit()
    get_identity(request).audit(actor_id=staff.id, action="kb.version_created", target=f"{doc.id}@v{version.version_no}")
    return {**_overview(doc, version), "content_md": version.content_md}


# ---------------- Subida de archivos (alimenta a la IA tras autorizar) ----------------

@router.post("/documentos/archivo", status_code=201)
async def upload_document(
    db: Db,
    staff: Staff,
    request: Request,
    archivo: UploadFile = File(description="Archivo .md, .txt, .pdf o .docx (máx. 10 MB)"),
    titulo: str | None = Form(default=None, max_length=300),
    categoria: str = Form(default="General", min_length=2, max_length=60),
    roles: str = Form(default="empleado,agente,supervisor", description="Roles separados por coma"),
    autorizar: bool = Form(default=False, description="Solo supervisor: autorizar al subir"),
):
    """Convierte el archivo a Markdown y lo guarda como borrador. Con autorizar=true (supervisor)
    se generan los vectores de inmediato y la IA puede usarlo desde ese momento."""
    data = await archivo.read()
    try:
        suggested, content = extract_markdown(archivo.filename or "documento.txt", data)
    except FileImportError as exc:
        raise HTTPException(422, str(exc)) from exc
    roles_allowed = [r.strip() for r in roles.split(",") if r.strip()]
    if not roles_allowed or any(r not in ("empleado", "agente", "supervisor") for r in roles_allowed):
        raise HTTPException(422, "roles must be a comma-separated list of empleado, agente, supervisor")
    if autorizar and staff.role != "supervisor":
        raise HTTPException(403, "Only a supervisor can authorize")
    title = (titulo or suggested).strip()
    if len(title) < 5:
        title = f"Documento {title}".strip()
    doc_id = _new_document_id(db, title)
    doc = KbDocument(id=doc_id, current_version=1, authorized_version=None, status="draft")
    db.add(doc)
    db.flush()
    version = KbDocumentVersion(
        document_id=doc_id, version_no=1, title=title, kind="procedimiento", category=categoria.strip(),
        subcategory=None, roles_allowed=list(dict.fromkeys(roles_allowed)), sensitivity="interna",
        language="es-MX", tags=[], content_md=content, sha256=sha256(content.encode()).hexdigest(),
        source_file=archivo.filename, created_by=staff.id, created_by_name=staff.name,
        change_note=f"Importado desde el archivo {archivo.filename}",
    )
    db.add(version)
    db.commit()
    get_identity(request).audit(actor_id=staff.id, action="kb.file_uploaded", target=f"{doc_id} ({archivo.filename})")
    result = {**_overview(doc, version), "characters": len(content)}
    if autorizar:
        result["authorization"] = _authorize(doc_id, db, staff, request)
        db.refresh(doc)
        result["status"] = doc.status
    return result


# ---------------- Estadísticas para el dashboard ----------------

@router.get("/estadisticas")
def kb_stats(db: Db, staff: Staff):
    by_status = {s: n for s, n in db.execute(select(KbDocument.status, func.count()).group_by(KbDocument.status)).all()}
    since = datetime.now(timezone.utc) - timedelta(days=14)
    invocations = db.execute(select(AiInvocation.created_at, AiInvocation.abstained, AiInvocation.latency_ms)
                             .where(AiInvocation.created_at >= since)).all()
    per_day: dict[str, dict] = {}
    for created, abstained, _ in invocations:
        key = created.date().isoformat()
        bucket = per_day.setdefault(key, {"day": key, "answered": 0, "abstained": 0})
        bucket["abstained" if abstained else "answered"] += 1
    total = len(invocations)
    return {
        "documents": {s: by_status.get(s, 0) for s in ("authorized", "draft", "revoked")},
        "chunks": db.scalar(select(func.count(KbChunk.id))) or 0,
        "ai_last_14_days": {
            "total": total,
            "answered": sum(1 for _, a, _ in invocations if not a),
            "abstained": sum(1 for _, a, _ in invocations if a),
            "avg_latency_ms": round(sum(l for *_, l in invocations) / total) if total else None,
            "by_day": [per_day[k] for k in sorted(per_day)],
        },
        "embedding_model": settings.tsupp_embed_model,
        "chat_model": settings.tsupp_ai_model,
    }


# ---------------- Autorización (solo supervisor) ----------------

@router.post("/documentos/{document_id}/autorizar")
def authorize_document(document_id: str, db: Db, supervisor: Supervisor, request: Request):
    """La revisión del supervisor es una decisión explícita; los vectores existen solo después."""
    return _authorize(document_id, db, supervisor, request)


def _authorize(document_id: str, db, supervisor: Principal, request: Request) -> dict:
    doc = db.scalar(select(KbDocument).where(KbDocument.id == document_id).with_for_update())
    if doc is None:
        raise HTTPException(404, "Document not found")
    version = db.get(KbDocumentVersion, (document_id, doc.current_version))
    if version is None:
        raise HTTPException(409, "Document version missing")
    if (doc.status == "authorized" and doc.authorized_version == version.version_no
            and version.embedding_model == settings.tsupp_embed_model):
        n = db.scalar(select(func.count(KbChunk.id)).where(
            KbChunk.document_id == doc.id, KbChunk.version_no == version.version_no))
        if n:
            return {"id": doc.id, "version": version.version_no, "chunks": n, "already_authorized": True}

    pieces = split_version(version.title, version.content_md)
    try:
        vectors, model = embed_texts([part for _, part in pieces])
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        db.rollback()
        raise HTTPException(503, "Ollama embeddings unavailable or invalid; no changes committed") from exc

    db.execute(delete(KbChunk).where(KbChunk.document_id == doc.id, KbChunk.version_no == version.version_no))
    for i, ((section, content), vector) in enumerate(zip(pieces, vectors)):
        db.add(KbChunk(document_id=doc.id, version_no=version.version_no, ordinal=i, section=section,
                       text=content, embedding=vector, embedding_model=model))
    now = datetime.now(timezone.utc)
    doc.authorized_version = version.version_no
    doc.status = "authorized"
    doc.updated_at = now
    version.approved_by = supervisor.id
    version.approved_by_name = supervisor.name
    version.approved_at = now
    version.embedding_model = model
    db.commit()
    get_identity(request).audit(actor_id=supervisor.id, action="kb.document_authorized",
                                target=f"{doc.id}@v{version.version_no}")
    return {"id": doc.id, "version": version.version_no, "chunks": len(pieces), "model": model}


@router.post("/documentos/{document_id}/revocar")
def revoke_document(document_id: str, db: Db, supervisor: Supervisor, request: Request):
    doc = db.scalar(select(KbDocument).where(KbDocument.id == document_id).with_for_update())
    if doc is None:
        raise HTTPException(404, "Document not found")
    doc.status = "revoked"
    doc.authorized_version = None
    doc.updated_at = datetime.now(timezone.utc)
    db.commit()
    get_identity(request).audit(actor_id=supervisor.id, action="kb.document_revoked", target=doc.id)
    return {"id": doc.id, "status": "revoked"}


# ---------------- Búsqueda semántica (diagnóstico) ----------------

@router.get("/buscar")
def search_authorized(
    db: Db,
    user: CurrentUser,
    q: str = Query(min_length=4, max_length=500),
    limit: int = Query(default=5, ge=1, le=10),
):
    """Recuperación semántica de diagnóstico; *no* es una respuesta de IA ni garantía de confianza."""
    role = ROLE_MAP.get(user.role)
    if role is None:
        raise HTTPException(403, "Invalid role")
    try:
        vectors, model = embed_texts([q])
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        raise HTTPException(503, "Ollama embeddings unavailable or invalid") from exc
    # RBAC a nivel SQL: borradores, no aprobados o revocados nunca entran al resultado.
    query = text("""
        SELECT c.document_id, c.version_no, c.section, c.text AS fragment,
               v.title, v.category, v.source_file, v.source_revision,
               1 - (c.embedding <=> CAST(:embedding AS vector)) AS similarity
        FROM kb_chunk c
        JOIN kb_document d ON d.id = c.document_id
        JOIN kb_document_version v
          ON v.document_id = c.document_id AND v.version_no = c.version_no
        WHERE d.status = 'authorized'
          AND d.authorized_version = c.version_no
          AND v.approved_at IS NOT NULL
          AND :role = ANY(v.roles_allowed)
          AND c.embedding_model = :model
        ORDER BY c.embedding <=> CAST(:embedding AS vector)
        LIMIT :limit
    """)
    embedding = "[" + ",".join(str(x) for x in vectors[0]) + "]"
    rows = db.execute(query, {"embedding": embedding, "role": role, "model": model, "limit": limit}).mappings().all()
    return {
        "query": q,
        "embedding_model": model,
        "diagnostic_only": True,
        "results": [
            {
                "document_id": row["document_id"], "version": row["version_no"],
                "title": row["title"], "section": row["section"], "fragment": row["fragment"],
                "source_file": row["source_file"], "source_revision": row["source_revision"],
                "similarity": round(float(row["similarity"]), 5),
                "source_url": f"/api/v1/kb/documentos/{row['document_id']}/versiones/{row['version_no']}",
            }
            for row in rows
        ],
    }
