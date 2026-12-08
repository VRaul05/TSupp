"""Flujo completo de la KB contra PostgreSQL + pgvector reales (se omite sin TEST_DATABASE_URL)."""
from tests.conftest import SUPERVISOR, auth, pg

ARTICLE = {
    "title": "Cómo reportar una falla de la impresora",
    "category": "Tecnología / TI",
    "subcategory": "Impresoras",
    "content_md": "## Resumen\nReporta fallas de impresora a Informática.\n\n## Pasos\n1. Revisa el papel.\n2. Reporta la falla de la impresora con el número de inventario.",
}


@pg
def test_draft_authorize_search_and_suggest(client, identity, pg_db, fake_ollama):
    created = client.post("/api/v1/kb/documentos", headers=auth("agent-token"), json=ARTICLE)
    assert created.status_code == 201, created.text
    doc_id = created.json()["id"]
    assert created.json()["status"] == "draft"

    # Un empleado no ve borradores
    assert client.get("/api/v1/kb/documentos", headers=auth("employee-token")).json() == []
    assert [d["id"] for d in client.get("/api/v1/kb/documentos", headers=auth("agent-token")).json()] == [doc_id]

    authorized = client.post(f"/api/v1/kb/documentos/{doc_id}/autorizar", headers=auth("supervisor-token"))
    assert authorized.status_code == 200, authorized.text
    assert authorized.json()["chunks"] >= 1
    assert ("kb.document_authorized" in [a[1] for a in identity.audits])
    assert identity.audits[-1][0] == SUPERVISOR.id

    docs = client.get("/api/v1/kb/documentos", headers=auth("employee-token")).json()
    assert docs[0]["approved_by_name"] == SUPERVISOR.name

    hits = client.get("/api/v1/kb/buscar", params={"q": "falla de la impresora"}, headers=auth("employee-token")).json()
    assert hits["results"][0]["document_id"] == doc_id

    answer = client.post("/api/v1/ia/sugerir", headers=auth("employee-token"),
                         json={"pregunta": "¿Cómo reporto la falla de la impresora?"}).json()
    assert answer["estado"] == "respuesta_generada", answer
    assert answer["fuentes"][0]["document_id"] == doc_id


@pg
def test_new_version_keeps_authorized_until_approved(client, identity, pg_db, fake_ollama):
    doc_id = client.post("/api/v1/kb/documentos", headers=auth("agent-token"), json=ARTICLE).json()["id"]
    client.post(f"/api/v1/kb/documentos/{doc_id}/autorizar", headers=auth("supervisor-token"))
    v2 = client.post(f"/api/v1/kb/documentos/{doc_id}/versiones", headers=auth("agent-token"), json={
        "content_md": ARTICLE["content_md"] + "\n3. Si persiste, solicita mantenimiento.", "change_note": "Agrego paso 3"})
    assert v2.status_code == 201, v2.text
    assert v2.json()["current_version"] == 2
    assert v2.json()["authorized_version"] == 1
    employee_view = client.get("/api/v1/kb/documentos", headers=auth("employee-token")).json()[0]
    assert employee_view["displayed_version"] == 1
    history = client.get(f"/api/v1/kb/documentos/{doc_id}/versiones", headers=auth("supervisor-token")).json()
    assert [v["displayed_version"] for v in history] == [2, 1]
    assert client.post(f"/api/v1/kb/documentos/{doc_id}/versiones", headers=auth("agent-token"), json={
        "content_md": v2.json()["content_md"], "change_note": "sin cambios"}).status_code == 409


@pg
def test_revoked_document_disappears_for_employee(client, identity, pg_db, fake_ollama):
    doc_id = client.post("/api/v1/kb/documentos", headers=auth("agent-token"), json=ARTICLE).json()["id"]
    client.post(f"/api/v1/kb/documentos/{doc_id}/autorizar", headers=auth("supervisor-token"))
    assert client.post(f"/api/v1/kb/documentos/{doc_id}/revocar", headers=auth("supervisor-token")).status_code == 200
    assert client.get("/api/v1/kb/documentos", headers=auth("employee-token")).json() == []
    answer = client.post("/api/v1/ia/sugerir", headers=auth("employee-token"),
                         json={"pregunta": "¿Cómo reporto la falla de la impresora?"}).json()
    assert answer["estado"] == "sin_respuesta"


@pg
def test_import_g04_drafts(pg_db):
    from scripts.import_kb_drafts import import_all
    import_all()
    from sqlalchemy import text
    with pg_db.connect() as conn:
        assert conn.execute(text("select count(*) from kb_document where status='draft'")).scalar() == 9
        assert conn.execute(text("select count(*) from kb_eval_question")).scalar() == 112


@pg
def test_upload_file_authorize_and_ai_uses_it(client, identity, pg_db, fake_ollama):
    content = "# Falla de la impresora del piso 2\n\nReporta la falla de la impresora con el número de inventario a Informática."
    # Un agente sube un borrador; no puede autorizar al subir
    denied = client.post("/api/v1/kb/documentos/archivo", headers=auth("agent-token"),
                         files={"archivo": ("impresora.md", content.encode(), "text/markdown")},
                         data={"autorizar": "true"})
    assert denied.status_code == 403
    draft = client.post("/api/v1/kb/documentos/archivo", headers=auth("agent-token"),
                        files={"archivo": ("impresora.md", content.encode(), "text/markdown")},
                        data={"categoria": "Tecnología / TI"})
    assert draft.status_code == 201, draft.text
    assert draft.json()["status"] == "draft" and draft.json()["source_file"] == "impresora.md"
    # El supervisor sube y autoriza en un paso: la IA ya puede citarlo
    up = client.post("/api/v1/kb/documentos/archivo", headers=auth("supervisor-token"),
                     files={"archivo": ("impresora2.md", content.encode(), "text/markdown")},
                     data={"autorizar": "true", "titulo": "Impresora del piso 2"})
    assert up.status_code == 201, up.text
    assert up.json()["status"] == "authorized" and up.json()["authorization"]["chunks"] >= 1
    assert "kb.file_uploaded" in [a[1] for a in identity.audits]
    answer = client.post("/api/v1/ia/sugerir", headers=auth("employee-token"),
                         json={"pregunta": "¿Cómo reporto la falla de la impresora?"}).json()
    assert answer["estado"] == "respuesta_generada", answer
    bad = client.post("/api/v1/kb/documentos/archivo", headers=auth("agent-token"),
                      files={"archivo": ("x.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
    # Estadísticas y bitácora de IA
    stats = client.get("/api/v1/kb/estadisticas", headers=auth("supervisor-token")).json()
    assert stats["documents"]["authorized"] == 1 and stats["documents"]["draft"] == 1
    assert stats["ai_last_14_days"]["total"] == 1
    log = client.get("/api/v1/ia/invocaciones", headers=auth("supervisor-token")).json()
    assert len(log) == 1 and "question" not in log[0]
    assert client.get("/api/v1/ia/invocaciones", headers=auth("agent-token")).status_code == 403
