import os
import secrets

# Valores falsos SOLO para pruebas aisladas.
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)  # generado en cada ejecución
os.environ["INTERNAL_SERVICE_TOKEN"] = secrets.token_urlsafe(48)  # generado en cada ejecución
os.environ["INSTITUTIONAL_EMAIL_DOMAIN"] = "institution.example"
os.environ["SMTP_HOST"] = "localhost"
os.environ["SMTP_FROM"] = "noreply@institution.example"
os.environ["REGISTRY_URL"] = ""
os.environ.setdefault("SERVICE_URL", "http://service.test")
os.environ.setdefault("FRONTEND_ORIGIN", "http://frontend.test")
os.environ.setdefault("IDENTITY_URL", "http://identity.test")
os.environ.setdefault("KB_AI_URL", "http://kb-ai.test")
os.environ.setdefault("TSUPP_OLLAMA_URL", "http://127.0.0.1:9")
os.environ.setdefault("PASSWORD_RESET_BASE_URL", "http://frontend.test/reset-password")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.database import Base
from app.main import app
from app.models import arco, auth, user  # noqa

SERVICE_HEADERS = {"X-Service-Token": os.environ["INTERNAL_SERVICE_TOKEN"]}
PASSWORD = "LongPassphrase-for-Tests!"


@pytest.fixture
def db_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    yield factory
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def client(db_factory):
    def session_override():
        with db_factory() as db:
            yield db
    app.dependency_overrides[get_db] = session_override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def users(db_factory):
    from app.core.security import hash_password
    from app.models.user import User
    with db_factory() as db:
        db.add_all([
            User(name="Supervisor", email="admin@institution.example", role="supervisor",
                 password_hash=hash_password(PASSWORD)),
            User(name="Employee", email="emp@institution.example", role="employee",
                 password_hash=hash_password(PASSWORD)),
            User(name="Agent", email="agent@institution.example", role="support_agent",
                 password_hash=hash_password(PASSWORD)),
        ])
        db.commit()
    return {"admin": "admin@institution.example", "employee": "emp@institution.example",
            "agent": "agent@institution.example"}


def bearer(client, email, password=PASSWORD) -> dict:
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
