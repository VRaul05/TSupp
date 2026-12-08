"""Pruebas de kb-ai.

- Las pruebas "unitarias" no necesitan base de datos ni otros servicios.
- Las pruebas marcadas con `pg` usan un PostgreSQL real con pgvector
  (TEST_DATABASE_URL). En CI lo provee un contenedor de servicio; si la
  variable no existe, esas pruebas se omiten.
- identity y Ollama se sustituyen por dobles de prueba (fakes).
"""
import os
import secrets
import threading
from http.server import HTTPServer
from uuid import UUID

os.environ.setdefault("DATABASE_URL", os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://x:y@127.0.0.1:1/none"))
os.environ["INTERNAL_SERVICE_TOKEN"] = secrets.token_urlsafe(48)  # generado en cada ejecución
os.environ["REGISTRY_URL"] = ""
os.environ.setdefault("SERVICE_URL", "http://service.test")
os.environ.setdefault("FRONTEND_ORIGIN", "http://frontend.test")
os.environ.setdefault("IDENTITY_URL", "http://identity.test")
os.environ.setdefault("KB_AI_URL", "http://kb-ai.test")
os.environ.setdefault("TSUPP_OLLAMA_URL", "http://127.0.0.1:9")
os.environ.setdefault("PASSWORD_RESET_BASE_URL", "http://frontend.test/reset-password")
os.environ["KB_AUTO_IMPORT"] = "false"

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.identity_client import Principal
from app.main import app

EMPLOYEE = Principal(UUID("00000000-0000-0000-0000-000000000001"), "Raúl Empleado", "emp@x.mx", "employee")
AGENT = Principal(UUID("00000000-0000-0000-0000-000000000002"), "Ana Agente", "agent@x.mx", "support_agent")
SUPERVISOR = Principal(UUID("00000000-0000-0000-0000-000000000003"), "Sofía Supervisora", "sup@x.mx", "supervisor")
TOKENS = {"employee-token": EMPLOYEE, "agent-token": AGENT, "supervisor-token": SUPERVISOR}


class FakeIdentity:
    """Doble de prueba del servicio identity."""
    def __init__(self):
        self.down = False
        self.audits: list[tuple] = []

    def introspect(self, token):
        if self.down:
            raise HTTPException(503, "Identity service unavailable")
        return TOKENS.get(token)

    def audit(self, *, actor_id, action, target):
        self.audits.append((actor_id, action, target))


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def identity():
    fake = FakeIdentity()
    original = app.state.identity
    app.state.identity = fake
    yield fake
    app.state.identity = original


@pytest.fixture
def client(identity):
    with TestClient(app) as c:
        app.state.identity = identity  # el lifespan crea un cliente real; se reemplaza por el doble
        yield c


# ---------------- PostgreSQL real (opcional) ----------------

PG_URL = os.environ.get("TEST_DATABASE_URL")
pg = pytest.mark.skipif(not PG_URL, reason="TEST_DATABASE_URL no definido")


@pytest.fixture
def pg_db():
    """Base limpia con las migraciones reales de Alembic."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.core.database import engine
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")
    yield engine


@pytest.fixture
def fake_ollama(monkeypatch):
    """Ollama falso en un puerto local: embeddings deterministas y respuesta JSON citada."""
    from tests.fake_ollama import Handler
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    from app.core.config import settings
    monkeypatch.setattr(settings, "tsupp_ollama_url", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(settings, "tsupp_ai_min_similarity", 0.30)
    yield server
    server.shutdown()
