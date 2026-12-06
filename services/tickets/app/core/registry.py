"""Cliente del registro de servicios (registro + latido + descubrimiento).

Al arrancar, el servicio se registra con su nombre y URL interna, y envía un
latido cada HEARTBEAT_SECONDS. Si el registro se reinicia y "olvida" al
servicio, el latido recibe 404 y el servicio se vuelve a registrar.

`resolve(nombre)` devuelve la URL de una instancia sana del servicio pedido y,
si el registro no responde, usa la URL de respaldo de la configuración.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid

import httpx

log = logging.getLogger("registry")
HEARTBEAT_SECONDS = 10
CACHE_SECONDS = 15


class RegistryClient:
    def __init__(self, registry_url: str, token: str, name: str, url: str, version: str):
        self.registry_url = registry_url.rstrip("/")
        self.headers = {"X-Service-Token": token}
        self.instance_id = f"{name}-{uuid.uuid4().hex[:8]}"
        self.name, self.url, self.version = name, url, version
        self._task: asyncio.Task | None = None
        self._cache: dict[str, tuple[float, str]] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.registry_url)

    async def _register(self, client: httpx.AsyncClient) -> None:
        await client.post(f"{self.registry_url}/registry/v1/register", headers=self.headers, json={
            "name": self.name, "instance_id": self.instance_id, "url": self.url,
            "health_url": f"{self.url}/health", "version": self.version,
        })

    async def _loop(self) -> None:
        async with httpx.AsyncClient(timeout=5) as client:
            registered = False
            while True:
                try:
                    if not registered:
                        await self._register(client)
                        registered = True
                        log.info("registered %s as %s", self.name, self.instance_id)
                    else:
                        r = await client.put(
                            f"{self.registry_url}/registry/v1/heartbeat/{self.name}/{self.instance_id}",
                            headers=self.headers)
                        if r.status_code == 404:
                            registered = False
                            continue
                except httpx.HTTPError:
                    registered = False
                await asyncio.sleep(HEARTBEAT_SECONDS)

    def start(self) -> None:
        if self.enabled and self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        if self.enabled:
            try:
                async with httpx.AsyncClient(timeout=3) as client:
                    await client.delete(
                        f"{self.registry_url}/registry/v1/deregister/{self.name}/{self.instance_id}",
                        headers=self.headers)
            except httpx.HTTPError:
                pass

    def resolve(self, service: str, fallback: str) -> str:
        """Descubrimiento del lado del cliente con caché corta y respaldo."""
        if not self.enabled:
            return fallback.rstrip("/")
        cached = self._cache.get(service)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        try:
            r = httpx.get(f"{self.registry_url}/registry/v1/services/{service}", timeout=2)
            if r.status_code == 200:
                instances = [i for i in r.json().get("instances", []) if i.get("status") == "up"]
                if instances:
                    url = instances[0]["url"].rstrip("/")
                    self._cache[service] = (time.monotonic(), url)
                    return url
        except httpx.HTTPError:
            pass
        return fallback.rstrip("/")
