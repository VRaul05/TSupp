"""Authenticated local AI endpoints. No tool execution or ticket writes."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, require_roles
from app.core.identity_client import Principal
from app.models.ai import AiInvocation
from app.services.ai_rag import suggest_from_kb

router = APIRouter(prefix="/api/v1/ia", tags=["IA / RAG"])


class SuggestRequest(BaseModel):
    pregunta: str = Field(min_length=4, max_length=500)


@router.post("/sugerir")
def suggest(payload: SuggestRequest, db: Db, user: CurrentUser):
    """RAG experimental: citation identifiers validated; grounding under evaluation."""
    return suggest_from_kb(db=db, user=user, question=payload.pregunta.strip())


@router.get("/invocaciones")
def list_invocations(
    db: Db,
    supervisor: Annotated[Principal, Depends(require_roles("supervisor"))],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Bitácora de uso de la IA (solo identificadores y diagnóstico; nunca el texto de la pregunta)."""
    rows = db.scalars(select(AiInvocation).order_by(AiInvocation.created_at.desc()).limit(limit)).all()
    return [{
        "id": r.id, "created_at": r.created_at, "user_id": r.user_id, "role": r.role,
        "model": r.model_name, "abstained": r.abstained, "reason": r.reason,
        "max_similarity": r.max_similarity, "latency_ms": r.latency_ms,
        "sources": r.source_ids,
    } for r in rows]
