"""tickets: solicitudes de autoservicio, tickets, adjuntos y notificaciones."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.attachments import router as attachments_router
from app.api.notifications import router as notifications_router
from app.api.requests import router as requests_router
from app.api.tickets import router as tickets_router
from app.core.clients import IdentityClient, KbAiClient
from app.core.config import settings
from app.core.database import engine
from app.core.errors import install_error_handlers
from app.core.registry import RegistryClient

registry = RegistryClient(settings.registry_url, settings.internal_service_token,
                          settings.service_name, settings.service_url, settings.service_version)


@asynccontextmanager
async def lifespan(_: FastAPI):
    registry.start()
    yield
    await registry.stop()


app = FastAPI(
    title="TSupp · tickets",
    version=settings.service_version,
    description="Solicitudes de autoservicio, ciclo de vida de tickets, adjuntos y notificaciones.",
    lifespan=lifespan,
    # Rutas únicas por servicio: el gateway publica la documentación de cada uno.
    docs_url="/docs/tickets", openapi_url="/openapi/tickets.json", redoc_url=None,
)
app.state.identity = IdentityClient(registry.resolve)
app.state.kbai = KbAiClient(registry.resolve)
install_error_handlers(app, settings.service_name)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(requests_router)
app.include_router(tickets_router)
app.include_router(attachments_router)
app.include_router(notifications_router)


@app.get("/health", tags=["Salud"])
def health():
    return {"status": "ok", "service": settings.service_name, "version": settings.service_version}


@app.get("/health/ready", tags=["Salud"])
def ready():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok", "service": settings.service_name, "database": "connected"}
