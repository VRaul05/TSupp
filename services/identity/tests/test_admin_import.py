"""Alta masiva por CSV, contraseña temporal y estadísticas (solo supervisor)."""
from tests.conftest import bearer

CSV = """nombre,correo,rol,contraseña
Ana Pérez,ana@institution.example,empleado,
Luis Gómez,luis@institution.example,agente,Contrasena-larga-123
Repetido,emp@institution.example,empleado,
Sin dominio,otro@gmail.com,empleado,
Rol malo,rol@institution.example,director,
"""


def test_import_dry_run_then_create(client, users):
    h = bearer(client, users["admin"])
    dry = client.post("/api/v1/admin/users/importar", headers=h, json={"csv": CSV, "dry_run": True}).json()
    assert (dry["valid"], dry["existing"], dry["errors"], dry["created"]) == (2, 1, 2, 0)
    assert client.get("/api/v1/admin/users", headers=h).json().__len__() == 3  # nada creado

    real = client.post("/api/v1/admin/users/importar", headers=h, json={"csv": CSV}).json()
    assert real["created"] == 2
    ana = next(r for r in real["rows"] if r["email"] == "ana@institution.example")
    luis = next(r for r in real["rows"] if r["email"] == "luis@institution.example")
    assert ana["temporary_password"] and luis["temporary_password"] is None
    # La contraseña temporal funciona para iniciar sesión
    ok = client.post("/api/v1/auth/login", json={"email": ana["email"], "password": ana["temporary_password"]})
    assert ok.status_code == 200
    roles = {u["email"]: u["role"] for u in client.get("/api/v1/admin/users", headers=h).json()}
    assert roles["luis@institution.example"] == "support_agent"


def test_import_semicolon_and_bad_header(client, users):
    h = bearer(client, users["admin"])
    r = client.post("/api/v1/admin/users/importar", headers=h,
                    json={"csv": "nombre;correo;rol\nMara;mara@institution.example;supervisor\n"}).json()
    assert r["created"] == 1
    bad = client.post("/api/v1/admin/users/importar", headers=h, json={"csv": "a,b,c\n1,2,3\n"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"


def test_import_forbidden_for_agent(client, users):
    h = bearer(client, users["agent"])
    assert client.post("/api/v1/admin/users/importar", headers=h, json={"csv": CSV}).status_code == 403
    assert client.get("/api/v1/admin/users/estadisticas", headers=h).status_code == 403


def test_temporary_password_and_stats(client, users):
    h = bearer(client, users["admin"])
    emp = next(u for u in client.get("/api/v1/admin/users", headers=h).json() if u["role"] == "employee")
    tmp = client.post(f"/api/v1/admin/users/{emp['id']}/contrasena-temporal", headers=h).json()["temporary_password"]
    assert client.post("/api/v1/auth/login", json={"email": emp["email"], "password": tmp}).status_code == 200
    stats = client.get("/api/v1/admin/users/estadisticas", headers=h).json()
    assert stats["total_users"] == 3 and stats["by_role"]["employee"] == 1
    assert stats["logins_last_7_days"] >= 2 and stats["logins_by_day"]
