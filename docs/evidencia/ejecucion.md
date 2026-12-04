# Evidencia de ejecución

Generado con `infrastructure/scripts/collect_evidence.sh` el 2026-12-04 09:07 CST sobre el commit `add1342`.

## C1/C6 · Contenedores del sistema (docker compose ps)

```
SERVICE       IMAGE                                                                     STATUS                            PORTS
frontend      tsupp-frontend                                                            Up 18 seconds (healthy)           80/tcp
gateway       tsupp-gateway                                                             Up 7 seconds (health: starting)   0.0.0.0:8080->80/tcp
identity      sha256:c1f97ae7036614aa66200d5cd5d63f67907588afc931c541e9935c93e239caab   Up 2 minutes (healthy)            8000/tcp
identity-db   postgres:16-alpine                                                        Up 3 minutes (healthy)            
kb-ai         sha256:f2b7b90105f8edd94a83f04449246c883d73b4979c4417535a8a3967513ae2dd   Up 3 minutes (healthy)            8000/tcp
kb-db         pgvector/pgvector:pg16                                                    Up 3 minutes (healthy)            
ollama        ollama/ollama:latest                                                      Up 3 minutes (healthy)            
registry      sha256:f9f04796635075c42f3d0694c2b6baec84d7f6ec1d4e582fd51aa842f5720ef1   Up 3 minutes (healthy)            8000/tcp
tickets       sha256:95dadf9b89a493ccc4aa0ae7c87b2de50818115d8e1e70c62e4dfe48eea9803a   Up 3 minutes (healthy)            8000/tcp
tickets-db    postgres:16-alpine                                                        Up 3 minutes (healthy)            
```

## C2 · Una base por servicio: bases y tablas de cada una

```
[identity-db] base 'identity':
alembic_version, arco_requests, audit_events, auth_sessions, password_reset_tokens, users
[kb-db] base 'kbai':
ai_invocation, alembic_version, kb_chunk, kb_document, kb_document_version, kb_eval_question
[tickets-db] base 'tickets':
alembic_version, attachments, notification_preferences, notifications, support_requests, ticket_events, tickets
```

## C2/C9 · Aislamiento de red: tickets no puede ni resolver la base de identity

```
identity-db → NO alcanzable (otra red)
kb-db → NO alcanzable (otra red)
tickets-db → alcanzable
```

## C2 · Búsqueda de consultas a tablas ajenas (resultado esperado: ninguna)

```
identity  es dueño de: arco_requests, audit_events, auth_sessions, password_reset_tokens, users
kb-ai     es dueño de: ai_invocation, kb_chunk, kb_document, kb_document_version, kb_eval_question
tickets   es dueño de: attachments, notification_preferences, notifications, support_requests, ticket_events, tickets

Resultado: 0 consultas a tablas de otro servicio.
```

## C3 · Contratos servidos por el gateway

```
identity  /docs/identity  → 200   /openapi/identity.json → 200
kb-ai     /docs/kb-ai     → 200   /openapi/kb-ai.json → 200
tickets   /docs/tickets   → 200   /openapi/tickets.json → 200
registry  /docs/registry  → 200   /openapi/registry.json → 200
```

## C4/C7 · Registro de servicios (GET /api/v1/registro)

```
identity  http://identity:8000   up    último latido hace 3.9 s
kb-ai     http://kb-ai:8000      up    último latido hace 2.9 s
tickets   http://tickets:8000    up    último latido hace 3.8 s
```

## C5/C9 · Rutas internas NO publicadas por el gateway

```
POST /internal/v1/introspect      → 404
GET  /internal/v1/users           → 404
POST /registry/v1/register        → 404
Puertos publicados al anfitrión (solo el gateway):
gateway 0.0.0.0:8080->80/tcp
```

## C9 · Llamada interna sin X-Service-Token desde la red de servicios → 401

```
GET identity:8000/internal/v1/users sin token → 401 {"error":{"code":"unauthorized","message":"Invalid service credentials","service":"identity"},"detail":"Invalid service 
```

## C9 · La IA no responde sin credenciales

```
POST /api/v1/ia/sugerir sin token → {"error":{"code":"unauthorized","message":"Invalid or expired session","service":"kb-ai"},"detail":"Invalid or expired session"} (401)
```

## C9 · CORS restringido: origen ajeno no recibe Access-Control-Allow-Origin

```
http://localhost:8080            → Access-Control-Allow-Origin: http://localhost:8080
http://sitio-ajeno.example       → Access-Control-Allow-Origin: None
```

## C8 · Formato de error común (401, 403, 404, 409, 422)

```
401: {"error":{"code":"unauthorized","message":"Invalid or expired session","service":"tickets"},"detail":"Invalid or expired session"}
403: {"error":{"code":"forbidden","message":"Insufficient permissions","service":"tickets"},"detail":"Insufficient permissions"}
404: {"error":{"code":"not_found","message":"Ticket not found","service":"tickets"},"detail":"Ticket not found"}
422: {"error":{"code":"validation_error","message":"Invalid request data","service":"tickets","fields":[{"field":"category","message":"Input should be 'ti', 'edificio' or 'otro'"},{"field":"title","message":"Field required"},{"field":"description","message":"Field …
409: {"error":{"code":"conflict","message":"Request is no longer in self-service","service":"tickets"},"detail":"Request is no longer in self-service"}
```

## C4 · Degradación controlada: identity apagado → kb-ai y tickets responden 503 (nunca acceso libre)

```
GET  /api/v1/kb/documentos  → {"error":{"code":"service_unavailable","message":"Identity service unavailable","service":"kb-ai"},"detail":"Identity service unavailable"} (503)
GET  /api/v1/tickets        → {"error":{"code":"service_unavailable","message":"Identity service unavailable","service":"tickets"},"detail":"Identity service unavailable"} (503)
POST /api/v1/auth/login     → {"error":{"code":"service_unavailable","message":"Service temporarily unavailable","service":"gateway"},"detail":"Service temporarily unavailable"} (503)
```

## C4 · Timeouts configurados en los clientes HTTP entre servicios

```
  services/identity/app/core/registry.py:44:        async with httpx.AsyncClient(timeout=5) as client:
  services/identity/app/core/registry.py:72:                async with httpx.AsyncClient(timeout=3) as client:
  services/identity/app/core/registry.py:87:            r = httpx.get(f"{self.registry_url}/registry/v1/services/{service}", timeout=2)
  services/kb-ai/app/core/identity_client.py:56:                           headers=self.headers, timeout=5)
  services/kb-ai/app/core/identity_client.py:79:            httpx.post(f"{self.base_url()}/internal/v1/audit", headers=self.headers, timeout=5, json={
  services/kb-ai/app/core/registry.py:44:        async with httpx.AsyncClient(timeout=5) as client:
  services/kb-ai/app/core/registry.py:72:                async with httpx.AsyncClient(timeout=3) as client:
  services/kb-ai/app/core/registry.py:87:            r = httpx.get(f"{self.registry_url}/registry/v1/services/{service}", timeout=2)
  services/tickets/app/core/clients.py:64:                           headers=self.headers, timeout=5)
  services/tickets/app/core/clients.py:83:                          headers=self.headers, timeout=5)
  services/tickets/app/core/clients.py:92:            r = httpx.get(f"{self.base_url()}/internal/v1/users/{user_id}", headers=self.headers, timeout=5)
  services/tickets/app/core/clients.py:103:            httpx.post(f"{self.base_url()}/internal/v1/audit", headers=self.headers, timeout=5, json={
  services/tickets/app/core/clients.py:123:                           headers={"Authorization": f"Bearer {user_token}"}, timeout=200)
  services/tickets/app/core/clients.py:136:            r = httpx.post(f"{self.base_url()}/api/v1/kb/documentos", timeout=10,
  services/tickets/app/core/registry.py:44:        async with httpx.AsyncClient(timeout=5) as client:
  services/tickets/app/core/registry.py:72:                async with httpx.AsyncClient(timeout=3) as client:
  services/tickets/app/core/registry.py:87:            r = httpx.get(f"{self.registry_url}/registry/v1/services/{service}", timeout=2)
```

## C9 · Archivos versionados: no hay .env ni secretos

```
Archivos .env versionados: 0
.env.example
frontend/.env.example
Archivos versionados en total: 318
```
