"""kb-ai: base de conocimiento versionada + asistente RAG con IA local (Ollama)."""
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.ai import router as ai_router
from app.api.kb import router as kb_router
from app.core.config import settings
from app.core.database import engine
from app.core.errors import install_error_handlers
from app.core.identity_client import IdentityClient
from app.core.registry import RegistryClient

registry = RegistryClient(settings.registry_url, settings.internal_service_token,
                          settings.service_name, settings.service_url, settings.service_version)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.identity = IdentityClient(registry.resolve)
    registry.start()
    yield
    await registry.stop()


app = FastAPI(
    title="TSupp · kb-ai",
    version=settings.service_version,
    description="Base de conocimiento versionada, búsqueda semántica (pgvector) y sugerencias RAG con Ollama.",
    lifespan=lifespan,
    # Rutas únicas por servicio: el gateway publica la documentación de cada uno.
    docs_url="/docs/kb-ai", openapi_url="/openapi/kb-ai.json", redoc_url=None,
)
app.state.identity = IdentityClient(registry.resolve)
install_error_handlers(app, settings.service_name)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(kb_router)
app.include_router(ai_router)


@app.get("/health", tags=["Salud"])
def health():
    return {"status": "ok", "service": settings.service_name, "version": settings.service_version}


@app.get("/health/ready", tags=["Salud"])
def ready():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    ollama = "unknown"
    try:
        r = httpx.get(f"{settings.tsupp_ollama_url.rstrip('/')}/api/tags", timeout=2)
        names = {m.get("name", "").split(":latest")[0] for m in r.json().get("models", [])}
        ollama = "ready" if {settings.tsupp_ai_model, settings.tsupp_embed_model} <= names else "models_missing"
    except (httpx.HTTPError, ValueError):
        ollama = "unreachable"
    # La base es obligatoria; Ollama se informa pero no bloquea (la API responde 503 en /ia si falta).
    return {"status": "ok", "service": settings.service_name, "database": "connected", "ollama": ollama}
