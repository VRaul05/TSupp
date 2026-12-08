"""Pruebas del servicio tickets con SQLite en memoria y dobles de identity y kb-ai."""
import os
import secrets
import tempfile
from uuid import UUID

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["INTERNAL_SERVICE_TOKEN"] = secrets.token_urlsafe(48)  # generado en cada ejecución
os.environ["REGISTRY_URL"] = ""
os.environ.setdefault("SERVICE_URL", "http://service.test")
os.environ.setdefault("FRONTEND_ORIGIN", "http://frontend.test")
os.environ.setdefault("IDENTITY_URL", "http://identity.test")
os.environ.setdefault("KB_AI_URL", "http://kb-ai.test")
os.environ.setdefault("TSUPP_OLLAMA_URL", "http://127.0.0.1:9")
os.environ.setdefault("PASSWORD_RESET_BASE_URL", "http://frontend.test/reset-password")
os.environ["ATTACHMENTS_DIR"] = tempfile.mkdtemp(prefix="tsupp-attachments-")

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.clients import Agent, Principal
from app.core.database import Base
from app.main import app
from app.models import tickets  # noqa: F401

EMPLOYEE = Principal(UUID("00000000-0000-0000-0000-00000000000e"), "Raúl Empleado", "raul@x.mx", "employee")
OTHER_EMPLOYEE = Principal(UUID("00000000-0000-0000-0000-00000000000f"), "Otra Persona", "otra@x.mx", "employee")
AGENT_A = Principal(UUID("00000000-0000-0000-0000-00000000000a"), "Ana Agente", "ana@x.mx", "support_agent")
AGENT_B = Principal(UUID("00000000-0000-0000-0000-00000000000b"), "Beto Agente", "beto@x.mx", "support_agent")
SUPERVISOR = Principal(UUID("00000000-0000-0000-0000-00000000000c"), "Sofía Supervisora", "sofia@x.mx", "supervisor")
TOKENS = {"emp": EMPLOYEE, "other": OTHER_EMPLOYEE, "ana": AGENT_A, "beto": AGENT_B, "sup": SUPERVISOR}


class FakeIdentity:
    def __init__(self):
        self.down = False
        self.audits = []
        self.agents = [Agent(AGENT_A.id, AGENT_A.name, AGENT_A.email), Agent(AGENT_B.id, AGENT_B.name, AGENT_B.email)]

    def introspect(self, token):
        return TOKENS.get(token)

    def list_agents(self):
        if self.down:
            raise HTTPException(503, "Identity service unavailable")
        return list(self.agents)

    def get_user(self, user_id):
        return next((a for a in self.agents if a.id == user_id), None)

    def audit(self, *, actor_id, action, target):
        self.audits.append((actor_id, action, target))


class FakeKbAi:
    def __init__(self):
        self.calls = []

    def suggest(self, *, user_token, question):
        self.calls.append(("suggest", user_token, question))
        return {"estado": "respuesta_generada", "sugerencias": [{"pasos": ["Reinicia"], "fuentes": ["S1"]}],
                "fuentes": [], "resumen": "ok", "modelo": "fake"}

    def create_draft(self, *, user_token, title, category, subcategory, content_md, source_ticket):
        self.calls.append(("draft", user_token, source_ticket))
        return {"id": "KB-010-SOLUCION", "status": "draft"}


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def fakes():
    identity, kbai = FakeIdentity(), FakeKbAi()
    app.state.identity, app.state.kbai = identity, kbai
    return identity, kbai


@pytest.fixture
def db_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def client(db_factory, fakes):
    def override():
        with db_factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        app.state.identity, app.state.kbai = fakes
        yield c
    app.dependency_overrides.clear()


REQUEST = {"category": "ti", "subcategory": "computadora", "impact": "bloqueante", "title": "Mi computadora no enciende",
           "description": "Desde esta mañana la computadora no enciende.", "location": "Edificio A"}


@pytest.fixture
def new_ticket(client):
    """Solicitud escalada a ticket por el empleado; devuelve el JSON del ticket."""
    def make(token="emp", **overrides):
        request = client.post("/api/v1/solicitudes", headers=auth(token), json={**REQUEST, **overrides}).json()
        result = client.post(f"/api/v1/solicitudes/{request['id']}/escalar", headers=auth(token),
                             json={"suggestionIds": ["s1"], "attemptedSteps": 2})
        assert result.status_code == 201, result.text
        return result.json()
    return make
