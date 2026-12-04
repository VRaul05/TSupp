from tests.conftest import AGENT_A, REQUEST, auth


def test_create_and_list_own_requests(client):
    created = client.post("/api/v1/solicitudes", headers=auth("emp"), json=REQUEST)
    assert created.status_code == 201
    body = created.json()
    assert body["id"].startswith("INC-") and body["status"] == "autoservicio"
    assert body["errorMessage"] is None  # contrato camelCase
    assert [r["id"] for r in client.get("/api/v1/solicitudes", headers=auth("emp")).json()] == [body["id"]]
    assert client.get("/api/v1/solicitudes", headers=auth("other")).json() == []
    assert client.get(f"/api/v1/solicitudes/{body['id']}", headers=auth("other")).status_code == 404


def test_only_employees_create_requests(client):
    assert client.post("/api/v1/solicitudes", headers=auth("ana"), json=REQUEST).status_code == 403
    assert client.post("/api/v1/solicitudes", json=REQUEST).status_code == 401


def test_validation(client):
    bad = client.post("/api/v1/solicitudes", headers=auth("emp"), json={**REQUEST, "category": "x", "title": ""})
    assert bad.status_code == 422
    fields = {f["field"] for f in bad.json()["error"]["fields"]}
    assert {"category", "title"} <= fields


def test_self_service_resolution_and_feedback(client):
    code = client.post("/api/v1/solicitudes", headers=auth("emp"), json=REQUEST).json()["id"]
    assert client.post(f"/api/v1/solicitudes/{code}/resuelta", headers=auth("emp")).json()["status"] == "resuelta_autoservicio"
    fb = client.post(f"/api/v1/solicitudes/{code}/feedback", headers=auth("emp"),
                     json={"rating": 5, "comment": "Muy útil", "aspects": ["claridad"]})
    assert fb.json()["feedback"]["rating"] == 5
    assert client.post(f"/api/v1/solicitudes/{code}/escalar", headers=auth("emp"), json={}).status_code == 409


def test_escalation_creates_assigned_ticket_once(client, fakes, new_ticket):
    ticket = new_ticket()
    assert ticket["id"].startswith("TK-")
    assert ticket["status"] == "asignado"
    assert ticket["priority"] == "alta"          # impacto bloqueante → prioridad alta
    assert ticket["technician"]["name"] == AGENT_A.name
    assert ticket["attemptedSteps"] == 2
    assert ticket["queuePosition"] == 1
    request = client.get(f"/api/v1/solicitudes/{ticket['requestId']}", headers=auth("emp")).json()
    assert request["status"] == "escalada" and request["ticketId"] == ticket["id"]
    again = client.post(f"/api/v1/solicitudes/{ticket['requestId']}/escalar", headers=auth("emp"), json={})
    assert again.json()["id"] == ticket["id"]   # idempotente
    assert ("ticket.created" in [a[1] for a in fakes[0].audits])


def test_least_loaded_agent_gets_next_ticket(new_ticket):
    first, second = new_ticket(), new_ticket()
    assert {first["technician"]["name"], second["technician"]["name"]} == {"Ana Agente", "Beto Agente"}


def test_identity_down_leaves_ticket_for_supervisor(fakes, new_ticket):
    fakes[0].down = True
    ticket = new_ticket()
    assert ticket["status"] == "nuevo" and ticket["technician"] is None
