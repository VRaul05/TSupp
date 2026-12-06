from datetime import timedelta

from app.models.tickets import Ticket
from app.services.lifecycle import now_utc
from tests.conftest import AGENT_B, auth


def tk(client, token, code):
    return client.get(f"/api/v1/tickets/{code}", headers=auth(token))


def test_visibility_by_role(client, new_ticket):
    ticket = new_ticket()
    code = ticket["id"]
    assert tk(client, "emp", code).status_code == 200
    assert tk(client, "other", code).status_code == 404
    assert tk(client, "ana", code).status_code == 200      # asignado a Ana
    assert tk(client, "beto", code).status_code == 404     # no es suyo
    assert tk(client, "sup", code).status_code == 200
    assert [t["id"] for t in client.get("/api/v1/tickets", headers=auth("beto")).json()] == []
    assert len(client.get("/api/v1/tickets", headers=auth("sup")).json()) == 1


def test_full_happy_path_with_notifications(client, fakes, new_ticket):
    code = new_ticket()["id"]
    assert client.post(f"/api/v1/tickets/{code}/estado", headers=auth("ana"),
                       json={"status": "en_proceso"}).json()["status"] == "en_proceso"
    waiting = client.post(f"/api/v1/tickets/{code}/solicitar-info", headers=auth("ana"),
                          json={"message": "Envía una foto del equipo, por favor."}).json()
    assert waiting["status"] == "en_espera_usuario" and waiting["pendingAction"].startswith("Envía")
    reply = client.post(f"/api/v1/tickets/{code}/comentarios", headers=auth("emp"), json={"text": "Adjunto la foto."})
    assert reply.json()["status"] == "en_proceso" and reply.json()["pendingAction"] is None
    solved = client.post(f"/api/v1/tickets/{code}/resolver", headers=auth("ana"),
                         json={"solution": "Se reemplazó la fuente de poder del equipo.", "saveKnowledge": True})
    assert solved.json()["status"] == "resuelto"
    assert solved.json()["resolution"]["technician"] == "Ana Agente"
    assert solved.json()["kbDraftId"] == "KB-010-SOLUCION"
    assert ("draft", "ana", code) in fakes[1].calls       # tickets → kb-ai con el token del agente
    closed = client.post(f"/api/v1/tickets/{code}/confirmar", headers=auth("emp")).json()
    assert closed["status"] == "cerrado" and closed["closedBy"] == "empleado" and closed["canReopen"]
    rated = client.post(f"/api/v1/tickets/{code}/calificar", headers=auth("emp"), json={"rating": 4, "comment": "Bien"})
    assert rated.json()["serviceRating"] == {"rating": 4, "comment": "Bien"}
    assert client.post(f"/api/v1/tickets/{code}/calificar", headers=auth("emp"), json={"rating": 5}).status_code == 409
    notes = client.get("/api/v1/notificaciones", headers=auth("emp")).json()
    kinds = [n["type"] for n in notes]
    assert "respuesta" in kinds and "resuelto" in kinds
    assert all(n["ticketId"] == code for n in notes)


def test_illegal_transition_is_409(client, new_ticket):
    code = new_ticket()["id"]
    response = client.post(f"/api/v1/tickets/{code}/resolver", headers=auth("ana"),
                           json={"solution": "Solución sin haber iniciado la atención."})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"
    assert client.post(f"/api/v1/tickets/{code}/estado", headers=auth("ana"),
                       json={"status": "cerrado"}).status_code == 422


def test_employee_cannot_use_support_actions(client, new_ticket):
    code = new_ticket()["id"]
    assert client.post(f"/api/v1/tickets/{code}/estado", headers=auth("emp"), json={"status": "en_proceso"}).status_code == 403
    assert client.post(f"/api/v1/tickets/{code}/comentarios", headers=auth("emp"),
                       json={"text": "x", "internal": True}).status_code == 403


def test_internal_notes_hidden_from_employee_and_edit_window(client, db_factory, new_ticket):
    code = new_ticket()["id"]
    staff_view = client.post(f"/api/v1/tickets/{code}/comentarios", headers=auth("ana"),
                             json={"text": "Revisar garantía del equipo.", "internal": True}).json()
    note = [e for e in staff_view["events"] if e["internal"]][0]
    assert all(not e["internal"] for e in tk(client, "emp", code).json()["events"])
    edited = client.patch(f"/api/v1/tickets/{code}/comentarios/{note['id']}", headers=auth("ana"),
                          json={"text": "Revisar garantía (vence 2027)."})
    assert edited.status_code == 200
    assert client.patch(f"/api/v1/tickets/{code}/comentarios/{note['id']}", headers=auth("sup"),
                        json={"text": "otro"}).status_code == 403   # solo su autor
    assert client.delete(f"/api/v1/tickets/{code}/comentarios/{note['id']}", headers=auth("ana")).status_code == 200


def test_escalate_and_supervisor_reassign(client, fakes, new_ticket):
    code = new_ticket()["id"]
    escalated = client.post(f"/api/v1/tickets/{code}/escalar", headers=auth("ana"),
                            json={"reason": "Requiere reasignación por especialidad"}).json()
    assert escalated["status"] == "escalado"
    agents = client.get("/api/v1/tickets/agentes", headers=auth("sup")).json()
    assert {a["name"] for a in agents} == {"Ana Agente", "Beto Agente"}
    assigned = client.post(f"/api/v1/tickets/{code}/asignar", headers=auth("sup"), json={"agentId": str(AGENT_B.id)})
    assert assigned.json()["status"] == "asignado" and assigned.json()["technician"]["name"] == "Beto Agente"
    assert tk(client, "beto", code).status_code == 200 and tk(client, "ana", code).status_code == 404
    assert client.get("/api/v1/tickets/agentes", headers=auth("ana")).status_code == 403


def test_reopen_and_cancel_rules(client, new_ticket):
    code = new_ticket()["id"]
    client.post(f"/api/v1/tickets/{code}/estado", headers=auth("ana"), json={"status": "en_proceso"})
    client.post(f"/api/v1/tickets/{code}/resolver", headers=auth("ana"),
                json={"solution": "Se reemplazó la fuente de poder del equipo."})
    assert client.post(f"/api/v1/tickets/{code}/cancelar", headers=auth("emp"), json={}).status_code == 409
    assert client.post(f"/api/v1/tickets/{code}/reabrir", headers=auth("emp"), json={"reason": "no"}).status_code == 422
    reopened = client.post(f"/api/v1/tickets/{code}/reabrir", headers=auth("emp"),
                           json={"reason": "Volvió a apagarse sola."}).json()
    assert reopened["status"] == "en_proceso" and reopened["reopenCount"] == 1
    assert reopened["technician"]["name"] == "Ana Agente"   # regresa al mismo técnico

    other = new_ticket()["id"]
    cancelled = client.post(f"/api/v1/tickets/{other}/cancelar", headers=auth("emp"), json={"reason": "Ya funciona"})
    assert cancelled.json()["status"] == "cancelado"


def test_auto_close_after_five_business_days(client, db_factory, new_ticket):
    code = new_ticket()["id"]
    client.post(f"/api/v1/tickets/{code}/estado", headers=auth("ana"), json={"status": "en_proceso"})
    client.post(f"/api/v1/tickets/{code}/resolver", headers=auth("ana"),
                json={"solution": "Se reemplazó la fuente de poder del equipo."})
    with db_factory() as db:
        ticket = db.get(Ticket, int(code.split("-")[1]) - 1000)
        ticket.resolved_at = now_utc() - timedelta(days=10)
        db.commit()
    data = tk(client, "emp", code).json()
    assert data["status"] == "cerrado" and data["closedBy"] == "automatico"


def test_support_created_ticket_and_classification(client):
    created = client.post("/api/v1/tickets", headers=auth("beto"), json={
        "title": "Proyector no enciende", "description": "Sala 3: el proyector no enciende.", "category": "ti",
        "subcategory": "Equipo audiovisual", "priority": "critica", "requesterName": "Dra. López",
        "answers": [{"question": "¿Hay clase?", "answer": "Sí, a las 10"}]})
    assert created.status_code == 201
    body = created.json()
    assert body["technician"]["name"] == "Beto Agente" and body["answers"][0]["answer"] == "Sí, a las 10"
    patched = client.patch(f"/api/v1/tickets/{body['id']}", headers=auth("beto"), json={"priority": "alta", "type": "solicitud"})
    assert patched.json()["priority"] == "alta" and patched.json()["type"] == "solicitud"
    assert client.patch(f"/api/v1/tickets/{body['id']}", headers=auth("beto"), json={}).status_code == 422
    answered = client.patch(f"/api/v1/tickets/{body['id']}", headers=auth("beto"),
                            json={"answers": [{"question": "¿Hay clase?", "answer": "No, se movió"}]})
    assert answered.json()["answers"][0]["answer"] == "No, se movió"


def test_ai_suggestions_go_through_kb_ai(client, fakes, new_ticket):
    code = new_ticket()["id"]
    result = client.get(f"/api/v1/tickets/{code}/sugerencias", headers=auth("ana"))
    assert result.status_code == 200 and result.json()["estado"] == "respuesta_generada"
    assert fakes[1].calls[-1][0:2] == ("suggest", "ana")
    assert "computadora" in fakes[1].calls[-1][2].lower()
    assert client.get(f"/api/v1/tickets/{code}/sugerencias", headers=auth("emp")).status_code == 403
