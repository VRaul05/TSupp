"""Derechos ARCO del titular de los datos (antes era un formulario simulado)."""
import secrets
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.auth import audit
from app.api.deps import CurrentUser, Db
from app.models.arco import ArcoRequest

router = APIRouter(prefix="/api/v1/privacidad", tags=["Privacidad"])


class ArcoCreate(BaseModel):
    right: Literal["acceso", "rectificacion", "cancelacion", "oposicion"]
    detail: str = Field(min_length=10, max_length=2000)


class ArcoCreated(BaseModel):
    folio: str
    status: str


@router.post("/arco", response_model=ArcoCreated, status_code=201)
def create_arco_request(payload: ArcoCreate, user: CurrentUser, db: Db):
    folio = f"ARCO-{secrets.token_hex(3).upper()}"
    db.add(ArcoRequest(folio=folio, user_id=user.id, right=payload.right, detail=payload.detail.strip()))
    audit(db, actor=user, action="privacy.arco_requested", target=folio)
    db.commit()
    return ArcoCreated(folio=folio, status="recibida")
