import os
import secrets

os.environ["INTERNAL_SERVICE_TOKEN"] = secrets.token_urlsafe(48)  # generado en cada ejecución
os.environ["FRONTEND_ORIGIN"] = "http://frontend.test"
os.environ["REGISTRY_TTL_SECONDS"] = "30"

import time

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)
H = {"X-Service-Token": os.environ["INTERNAL_SERVICE_TOKEN"]}
REG = {"name": "identity", "instance_id": "identity-1", "url": "http://identity:8000",
       "health_url": "http://identity:8000/health", "version": "1.0.0"}


def setup_function():
    main._services.clear()


def test_register_lookup_and_list():
    assert client.post("/registry/v1/register", json=REG, headers=H).status_code == 201
    found = client.get("/registry/v1/services/identity").json()
    assert found["instances"][0]["url"] == "http://identity:8000"
    assert found["instances"][0]["status"] == "up"
    assert "identity" in client.get("/registry/v1/services").json()["services"]


def test_writes_require_service_token():
    assert client.post("/registry/v1/register", json=REG).status_code == 401
    assert client.put("/registry/v1/heartbeat/identity/identity-1").status_code == 401


def test_unknown_heartbeat_asks_to_register_again():
    assert client.put("/registry/v1/heartbeat/identity/nope", headers=H).status_code == 404


def test_instance_goes_down_without_heartbeat():
    client.post("/registry/v1/register", json=REG, headers=H)
    main._services["identity"]["identity-1"]["last_heartbeat"] = time.time() - 60
    assert client.get("/registry/v1/services/identity").json()["instances"][0]["status"] == "down"
    client.put("/registry/v1/heartbeat/identity/identity-1", headers=H)
    assert client.get("/registry/v1/services/identity").json()["instances"][0]["status"] == "up"


def test_deregister_and_404():
    client.post("/registry/v1/register", json=REG, headers=H)
    client.delete("/registry/v1/deregister/identity/identity-1", headers=H)
    assert client.get("/registry/v1/services/identity").status_code == 404


def test_rejects_invalid_registration():
    assert client.post("/registry/v1/register", json={**REG, "url": "ftp://x"}, headers=H).status_code == 422


def test_public_status_hides_internal_urls():
    assert client.post("/registry/v1/register", json=REG, headers=H).status_code == 201
    body = client.get("/registry/v1/status").json()
    assert body["services"]["identity"][0]["status"] == "up"
    assert "url" not in body["services"]["identity"][0] and "identity:8000" not in str(body)
