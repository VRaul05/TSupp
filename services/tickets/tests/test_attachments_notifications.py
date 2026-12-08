from tests.conftest import REQUEST, auth


def test_attachment_upload_rules_and_access(client, new_ticket):
    code = client.post("/api/v1/solicitudes", headers=auth("emp"), json=REQUEST).json()["id"]
    ok = client.post(f"/api/v1/solicitudes/{code}/adjuntos", headers=auth("emp"),
                     files=[("files", ("foto.png", b"\x89PNG data", "image/png"))])
    assert ok.status_code == 201
    url = ok.json()[0]["url"]
    assert client.get(url, headers=auth("emp")).content == b"\x89PNG data"
    bad = client.post(f"/api/v1/solicitudes/{code}/adjuntos", headers=auth("emp"),
                      files=[("files", ("virus.exe", b"MZ", "application/octet-stream"))])
    assert bad.status_code == 422
    too_many = client.post(f"/api/v1/solicitudes/{code}/adjuntos", headers=auth("emp"),
                           files=[("files", (f"f{i}.txt", b"x", "text/plain")) for i in range(5)])
    assert too_many.status_code == 413
    # Al escalar, el adjunto pasa al ticket y el técnico asignado lo puede descargar.
    ticket = client.post(f"/api/v1/solicitudes/{code}/escalar", headers=auth("emp"), json={}).json()
    assert [a["name"] for a in ticket["attachments"]] == ["foto.png"]
    assert client.get(url, headers=auth("ana")).status_code == 200
    assert client.get(url, headers=auth("beto")).status_code == 404
    assert client.get(url, headers=auth("other")).status_code == 404


def test_notifications_read_and_preferences(client, new_ticket):
    new_ticket()
    notes = client.get("/api/v1/notificaciones", headers=auth("emp")).json()
    assert notes and not notes[0]["read"]
    assert client.post(f"/api/v1/notificaciones/{notes[0]['id']}/leida", headers=auth("emp")).json()["read"]
    assert client.post(f"/api/v1/notificaciones/{notes[0]['id']}/leida", headers=auth("other")).status_code == 404
    client.post("/api/v1/notificaciones/leer-todas", headers=auth("emp"))
    assert all(n["read"] for n in client.get("/api/v1/notificaciones", headers=auth("emp")).json())
    assert client.get("/api/v1/notificaciones/preferencias", headers=auth("emp")).json() == {
        "emailCopy": True, "push": False, "reminders": True}
    saved = client.put("/api/v1/notificaciones/preferencias", headers=auth("emp"),
                       json={"emailCopy": False, "push": True, "reminders": False})
    assert saved.json()["push"] is True
    assert client.get("/api/v1/notificaciones/preferencias", headers=auth("emp")).json()["emailCopy"] is False
