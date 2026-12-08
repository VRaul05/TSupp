"""Indicadores del dashboard (solo supervisor, solo datos propios de tickets)."""
from tests.conftest import auth


def test_stats_supervisor_only(client, new_ticket):
    code = new_ticket()["id"]
    client.post(f"/api/v1/tickets/{code}/estado", headers=auth("ana"), json={"status": "en_proceso"})
    client.post(f"/api/v1/tickets/{code}/resolver", headers=auth("ana"),
                json={"solution": "Se reemplazó la fuente de poder del equipo.", "saveKnowledge": False})
    new_ticket()
    s = client.get("/api/v1/tickets/estadisticas", headers=auth("sup"))
    assert s.status_code == 200, s.text
    data = s.json()
    assert data["total"] == 2 and data["open"] == 1
    assert data["by_status"]["resuelto"] == 1
    assert data["avg_resolution_hours"] is not None
    assert data["requests"]["escalated"] == 2
    assert any(a["name"] == "Ana Agente" for a in data["agents"])
    assert client.get("/api/v1/tickets/estadisticas", headers=auth("ana")).status_code == 403
    assert client.get("/api/v1/tickets/estadisticas", headers=auth("emp")).status_code == 403
