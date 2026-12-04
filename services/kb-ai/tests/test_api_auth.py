"""kb-ai delega la autenticación en identity (llamada HTTP)."""
from tests.conftest import auth


def test_health_does_not_need_identity(client):
    assert client.get("/health").json()["service"] == "kb-ai"


def test_missing_token_is_401_with_uniform_error(client):
    response = client.get("/api/v1/kb/documentos")
    assert response.status_code == 401
    assert response.json()["error"] == {"code": "unauthorized", "message": "Invalid or expired session",
                                        "service": "kb-ai"}


def test_token_rejected_by_identity_is_401(client):
    assert client.get("/api/v1/kb/documentos", headers=auth("revoked-token")).status_code == 401


def test_identity_down_is_503_not_open_access(client, identity):
    identity.down = True
    response = client.post("/api/v1/ia/sugerir", headers=auth("employee-token"), json={"pregunta": "¿Cómo reporto?"})
    assert response.status_code == 503


def test_employee_cannot_create_or_authorize(client):
    draft = {"title": "Reiniciar impresora", "category": "Redes", "content_md": "## Pasos\n1. Apagar y encender."}
    assert client.post("/api/v1/kb/documentos", headers=auth("employee-token"), json=draft).status_code == 403
    assert client.post("/api/v1/kb/documentos/KB-SIS-001/autorizar", headers=auth("agent-token")).status_code == 403


def test_validation_error_lists_fields(client):
    response = client.post("/api/v1/ia/sugerir", headers=auth("employee-token"), json={"pregunta": "x"})
    assert response.status_code == 422
    assert response.json()["error"]["fields"][0]["field"] == "pregunta"
