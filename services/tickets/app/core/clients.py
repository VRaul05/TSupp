"""Clientes HTTP hacia otros servicios (comunicación entre servicios por red).

- identity: validar tokens, listar agentes para asignar, auditar.
- kb-ai:    pedir sugerencias de IA para un ticket y crear borradores de
            conocimiento a partir de una solución.

Las URLs se obtienen del registro de servicios (con respaldo en configuración).
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from dataclasses import dataclass
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import settings

log = logging.getLogger("clients")
CACHE_SECONDS = 20


@dataclass(frozen=True)
class Principal:
    id: UUID
    name: str
    email: str
    role: str


@dataclass(frozen=True)
class Agent:
    id: UUID
    name: str
    email: str


class IdentityClient:
    def __init__(self, resolve_url):
        self._resolve = resolve_url
        self._cache: dict[str, tuple[float, Principal | None]] = {}
        self._lock = threading.Lock()

    @property
    def headers(self) -> dict:
        return {"X-Service-Token": settings.internal_service_token}

    def base_url(self) -> str:
        return self._resolve("identity", settings.identity_url)

    def introspect(self, token: str) -> Principal | None:
        key = hashlib.sha256(token.encode()).hexdigest()
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(key)
            if cached and now - cached[0] < CACHE_SECONDS:
                return cached[1]
        try:
            r = httpx.post(f"{self.base_url()}/internal/v1/introspect", json={"token": token},
                           headers=self.headers, timeout=5)
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Identity service unavailable") from exc
        principal = None
        if data.get("active") and data.get("user"):
            u = data["user"]
            principal = Principal(UUID(u["id"]), u["name"], u["email"], u["role"])
        with self._lock:
            if len(self._cache) > 5000:
                self._cache.clear()
            self._cache[key] = (now, principal)
        return principal

    def list_agents(self) -> list[Agent]:
        """Agentes activos para asignación automática o manual."""
        try:
            r = httpx.get(f"{self.base_url()}/internal/v1/users", params={"role": "support_agent"},
                          headers=self.headers, timeout=5)
            r.raise_for_status()
        except httpx.HTTPError as exc:
            log.warning("identity unavailable for agent list: %s", exc)
            raise HTTPException(503, "Identity service unavailable") from exc
        return [Agent(UUID(u["id"]), u["name"], u["email"]) for u in r.json() if u.get("is_active")]

    def get_user(self, user_id: UUID) -> Agent | None:
        try:
            r = httpx.get(f"{self.base_url()}/internal/v1/users/{user_id}", headers=self.headers, timeout=5)
            if r.status_code == 404:
                return None
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Identity service unavailable") from exc
        u = r.json()
        return Agent(UUID(u["id"]), u["name"], u["email"]) if u.get("is_active") else None

    def audit(self, *, actor_id: UUID | None, action: str, target: str) -> None:
        try:
            httpx.post(f"{self.base_url()}/internal/v1/audit", headers=self.headers, timeout=5, json={
                "actor_id": str(actor_id) if actor_id else None, "action": action,
                "target": target, "source_service": settings.service_name,
            }).raise_for_status()
        except httpx.HTTPError as exc:
            log.error("audit event lost (%s %s): %s", action, target, exc)


class KbAiClient:
    """kb-ai aplica sus propios permisos: se reenvía el token del usuario que hace la petición."""

    def __init__(self, resolve_url):
        self._resolve = resolve_url

    def base_url(self) -> str:
        return self._resolve("kb-ai", settings.kb_ai_url)

    def suggest(self, *, user_token: str, question: str) -> dict:
        try:
            r = httpx.post(f"{self.base_url()}/api/v1/ia/sugerir", json={"pregunta": question[:500]},
                           headers={"Authorization": f"Bearer {user_token}"}, timeout=200)
        except httpx.HTTPError as exc:
            raise HTTPException(503, "AI service unavailable") from exc
        if r.status_code >= 500:
            raise HTTPException(503, "AI service unavailable")
        if r.status_code >= 400:
            raise HTTPException(r.status_code, r.json().get("detail", "AI request rejected"))
        return r.json()

    def create_draft(self, *, user_token: str, title: str, category: str, subcategory: str | None,
                     content_md: str, source_ticket: str) -> dict | None:
        """Convierte una solución en borrador de conocimiento (lo autoriza después un supervisor)."""
        try:
            r = httpx.post(f"{self.base_url()}/api/v1/kb/documentos", timeout=10,
                           headers={"Authorization": f"Bearer {user_token}"},
                           json={"title": title[:300], "category": category, "subcategory": subcategory,
                                 "content_md": content_md, "source_ticket": source_ticket,
                                 "roles_allowed": ["empleado", "agente", "supervisor"]})
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as exc:
            log.warning("could not create KB draft from %s: %s", source_ticket, exc)
            return None
