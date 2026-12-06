"""identity: autenticación, cuentas, privacidad y auditoría centralizada."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.admin_audit import router as admin_audit_router
from app.api.admin_users import router as admin_users_router
from app.api.auth import router as auth_router
from app.api.internal import router as internal_router
from app.api.privacy import router as privacy_router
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
    title="TSupp · identity",
    version=settings.service_version,
    description="Autenticación (JWT + sesiones revocables), cuentas, privacidad y auditoría.",
    lifespan=lifespan,
    # Rutas únicas por servicio: el gateway publica la documentación de cada uno.
    docs_url="/docs/identity", openapi_url="/openapi/identity.json", redoc_url=None,
)
install_error_handlers(app, settings.service_name)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

app.include_router(auth_router)
app.include_router(admin_users_router)
app.include_router(admin_audit_router)
app.include_router(privacy_router)
app.include_router(internal_router)


@app.get("/health", tags=["Salud"])
def health():
    return {"status": "ok", "service": settings.service_name, "version": settings.service_version}


@app.get("/health/ready", tags=["Salud"])
def ready():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok", "service": settings.service_name, "database": "connected"}
