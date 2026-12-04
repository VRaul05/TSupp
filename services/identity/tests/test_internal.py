"""Contrato de la API interna que consumen kb-ai y tickets."""
from tests.conftest import SERVICE_HEADERS, bearer


def token_of(headers: dict) -> str:
    return headers["Authorization"].split(" ", 1)[1]


def test_internal_requires_service_token(client, users):
    assert client.get("/internal/v1/users").status_code == 401
    assert client.get("/internal/v1/users", headers={"X-Service-Token": "wrong"}).status_code == 401


def test_internal_error_format_is_uniform(client, users):
    body = client.get("/internal/v1/users").json()
    assert body["error"]["code"] == "unauthorized"
    assert body["error"]["service"] == "identity"


def test_introspect_active_and_revoked_token(client, users):
    headers = bearer(client, users["employee"])
    result = client.post("/internal/v1/introspect", headers=SERVICE_HEADERS, json={"token": token_of(headers)})
    assert result.status_code == 200
    data = result.json()
    assert data["active"] is True
    assert data["user"]["role"] == "employee"
    assert "password_hash" not in data["user"]

    client.post("/api/v1/auth/logout", headers=headers)
    revoked = client.post("/internal/v1/introspect", headers=SERVICE_HEADERS, json={"token": token_of(headers)})
    assert revoked.json() == {"active": False, "user": None, "session_id": None}


def test_introspect_rejects_garbage(client, users):
    result = client.post("/internal/v1/introspect", headers=SERVICE_HEADERS, json={"token": "not-a-jwt-token"})
    assert result.json()["active"] is False


def test_list_agents_for_assignment(client, users):
    agents = client.get("/internal/v1/users?role=support_agent", headers=SERVICE_HEADERS).json()
    assert [a["email"] for a in agents] == [users["agent"]]


def test_get_user_and_404(client, users):
    agents = client.get("/internal/v1/users?role=support_agent", headers=SERVICE_HEADERS).json()
    found = client.get(f"/internal/v1/users/{agents[0]['id']}", headers=SERVICE_HEADERS)
    assert found.json()["name"] == "Agent"
    missing = client.get("/internal/v1/users/00000000-0000-0000-0000-000000000000", headers=SERVICE_HEADERS)
    assert missing.status_code == 404


def test_audit_from_other_service(client, users):
    result = client.post("/internal/v1/audit", headers=SERVICE_HEADERS,
                         json={"action": "kb.document_authorized", "target": "KB-SIS-001", "source_service": "kb-ai"})
    assert result.status_code == 201
    admin = bearer(client, users["admin"])
    events = client.get("/api/v1/admin/audit", headers=admin).json()
    assert any(e["target"] == "kb-ai:KB-SIS-001" for e in events)


def test_privacy_acceptance_is_persisted(client, users):
    headers = bearer(client, users["employee"])
    assert client.get("/api/v1/auth/me", headers=headers).json()["privacy_accepted"] is False
    assert client.post("/api/v1/auth/me/privacidad", headers=headers).json()["privacy_accepted"] is True
    assert client.get("/api/v1/auth/me", headers=headers).json()["privacy_accepted"] is True


def test_arco_request(client, users):
    headers = bearer(client, users["employee"])
    result = client.post("/api/v1/privacidad/arco", headers=headers,
                         json={"right": "acceso", "detail": "Quiero conocer mis datos personales registrados."})
    assert result.status_code == 201
    assert result.json()["folio"].startswith("ARCO-")
    assert client.post("/api/v1/privacidad/arco", headers=headers,
                       json={"right": "otro", "detail": "x" * 20}).status_code == 422
