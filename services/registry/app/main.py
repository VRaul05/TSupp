"""registry: registro y descubrimiento de servicios de TSupp.

Cada servicio, al arrancar, se registra con su nombre y URL interna y manda un
latido cada 10 s. Una instancia sin latido por más de TTL segundos se marca
como "down". Los clientes preguntan aquí por la URL de un servicio sano
(descubrimiento del lado del cliente) y, si el registro no responde, usan su
URL de respaldo configurada.

Estado en memoria: si el registro se reinicia, los servicios se vuelven a
registrar solos en su siguiente latido (reciben 404 y repiten el registro).
"""
import hmac
import os
import threading
import time
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

TOKEN = os.environ.get("INTERNAL_SERVICE_TOKEN", "")
TTL_SECONDS = int(os.environ.get("REGISTRY_TTL_SECONDS", "30"))
FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "")
if len(TOKEN.encode()) < 32:
    raise RuntimeError("INTERNAL_SERVICE_TOKEN must contain at least 32 bytes of entropy")

app = FastAPI(title="TSupp · registry", version="1.0.0",
              docs_url="/docs/registry", openapi_url="/openapi/registry.json", redoc_url=None,
              description="Registro de servicios con latidos (heartbeat) y descubrimiento.")
# CORS restringido al origen del frontend (solo lectura); sin FRONTEND_ORIGIN no se permite ningún origen cruzado.
app.add_middleware(CORSMiddleware, allow_origins=[FRONTEND_ORIGIN] if FRONTEND_ORIGIN else [], allow_methods=["GET"],
                   allow_headers=["Accept"])

_lock = threading.Lock()
_services: dict[str, dict[str, dict]] = {}


def require_service(x_service_token: Annotated[str | None, Header()] = None) -> None:
    if not x_service_token or not hmac.compare_digest(x_service_token, TOKEN):
        raise HTTPException(401, "Invalid service credentials")


class Registration(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{1,30}$")
    instance_id: str = Field(min_length=3, max_length=60)
    url: str = Field(pattern=r"^https?://", max_length=200)
    health_url: str = Field(pattern=r"^https?://", max_length=250)
    version: str = Field(max_length=20)


def _view(instance: dict) -> dict:
    age = time.time() - instance["last_heartbeat"]
    return {**instance, "status": "up" if age <= TTL_SECONDS else "down",
            "seconds_since_heartbeat": round(age, 1)}


@app.post("/registry/v1/register", status_code=201, dependencies=[Depends(require_service)])
def register(payload: Registration):
    now = time.time()
    with _lock:
        _services.setdefault(payload.name, {})[payload.instance_id] = {
            **payload.model_dump(), "registered_at": now, "last_heartbeat": now}
    return {"registered": payload.instance_id}


@app.put("/registry/v1/heartbeat/{name}/{instance_id}", dependencies=[Depends(require_service)])
def heartbeat(name: str, instance_id: str):
    with _lock:
        instance = _services.get(name, {}).get(instance_id)
        if instance is None:
            raise HTTPException(404, "Unknown instance; register again")
        instance["last_heartbeat"] = time.time()
    return {"ok": True}


@app.delete("/registry/v1/deregister/{name}/{instance_id}", dependencies=[Depends(require_service)])
def deregister(name: str, instance_id: str):
    with _lock:
        _services.get(name, {}).pop(instance_id, None)
    return {"ok": True}


@app.get("/registry/v1/services")
def list_services():
    """Vista para el panel de demostración: todos los servicios y su estado."""
    with _lock:
        return {"ttl_seconds": TTL_SECONDS, "services": {
            name: [_view(i) for i in instances.values()] for name, instances in sorted(_services.items())}}


@app.get("/registry/v1/status")
def public_status():
    """Vista pública (la publica el gateway en /api/v1/registro): estado sin direcciones internas."""
    with _lock:
        return {"ttl_seconds": TTL_SECONDS, "services": {
            name: [{"status": v["status"], "seconds_since_heartbeat": v["seconds_since_heartbeat"]}
                   for v in (_view(i) for i in instances.values())]
            for name, instances in sorted(_services.items())}}


@app.get("/registry/v1/services/{name}")
def lookup(name: str):
    with _lock:
        instances = [_view(i) for i in _services.get(name, {}).values()]
    if not instances:
        raise HTTPException(404, "Service not registered")
    instances.sort(key=lambda i: (i["status"] != "up", -i["last_heartbeat"]))
    return {"name": name, "instances": instances}


@app.get("/health")
def health():
    return {"status": "ok", "service": "registry"}


@app.get("/health/ready")
def ready():
    return health()
