"""Cliente HTTP hacia el servicio identity.

- introspect(): valida el token del usuario en identity (con caché de 20 s para
  no llamar en cada petición). Si identity no responde → 503, nunca "acceso libre".
- audit(): envía eventos a la auditoría centralizada de identity.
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

log = logging.getLogger("identity_client")
CACHE_SECONDS = 20


@dataclass(frozen=True)
class Principal:
    """Usuario autenticado tal como lo describe identity (sin datos sensibles)."""
    id: UUID
    name: str
    email: str
    role: str


class IdentityClient:
    def __init__(self, resolve_url):
        self._resolve_url = resolve_url
        self._cache: dict[str, tuple[float, Principal | None]] = {}
        self._lock = threading.Lock()

    @property
    def headers(self) -> dict:
        return {"X-Service-Token": settings.internal_service_token}

    def base_url(self) -> str:
        return self._resolve_url("identity", settings.identity_url)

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
            log.warning("identity unavailable: %s", exc)
            raise HTTPException(503, "Identity service unavailable") from exc
        principal = None
        if data.get("active") and data.get("user"):
            u = data["user"]
            principal = Principal(id=UUID(u["id"]), name=u["name"], email=u["email"], role=u["role"])
        with self._lock:
            if len(self._cache) > 5000:
                self._cache.clear()
            self._cache[key] = (now, principal)
        return principal

    def forget(self, token: str) -> None:
        with self._lock:
            self._cache.pop(hashlib.sha256(token.encode()).hexdigest(), None)

    def audit(self, *, actor_id: UUID | None, action: str, target: str) -> None:
        """La auditoría no debe tumbar la operación: si falla, se registra en el log."""
        try:
            httpx.post(f"{self.base_url()}/internal/v1/audit", headers=self.headers, timeout=5, json={
                "actor_id": str(actor_id) if actor_id else None, "action": action,
                "target": target, "source_service": settings.service_name,
            }).raise_for_status()
        except httpx.HTTPError as exc:
            log.error("audit event lost (%s %s): %s", action, target, exc)
