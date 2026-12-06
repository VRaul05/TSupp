# Arquitectura de TSupp

## 1. Estilo

TSupp sigue una **arquitectura orientada a servicios**: el sistema se divide por
**dominio de negocio** en servicios que se despliegan por separado, son dueños
exclusivos de sus datos y colaboran mediante **contratos HTTP versionados**.

| Dominio | Servicio | Por qué es un servicio aparte |
|---|---|---|
| Identidad y acceso | `identity` | Todos dependen de él; sus datos (contraseñas, sesiones, auditoría) son los más sensibles y deben aislarse. |
| Conocimiento e IA | `kb-ai` | Necesita pgvector y acceso a Ollama; su carga (embeddings, LLM) es muy distinta a la del resto. |
| Atención de solicitudes | `tickets` | Es el dominio principal del sistema; evoluciona rápido y no debe arrastrar a los demás. |
| Infraestructura | `registry`, `gateway` | Descubrimiento de servicios y punto de entrada único. |

## 2. Propiedad de los datos

Cada servicio tiene **su propia base PostgreSQL**, en una **red Docker interna**
a la que solo ese servicio está conectado. Ningún servicio lee la base de otro.

| Base | Tablas | Dueño |
|---|---|---|
| `identity-db` | `users`, `auth_sessions`, `password_reset_tokens`, `audit_events` (solo inserción, trigger), `arco_requests` | identity |
| `kb-db` | `kb_document`, `kb_document_version`, `kb_chunk` (vector 1024), `kb_eval_question`, `ai_invocation` | kb-ai |
| `tickets-db` | `support_requests`, `tickets`, `ticket_events`, `attachments`, `notifications`, `notification_preferences` | tickets |

**Referencias entre servicios:** como `users` vive en identity, las demás bases
guardan solo el **UUID** del usuario (sin llave foránea) y, cuando hace falta
mostrarlo, una **copia del nombre** (`assignee_name`, `approved_by_name`). Es una
desnormalización intencional: kb-ai y tickets siguen funcionando aunque identity
esté momentáneamente caído para consultas de nombres.

## 3. Comunicación entre servicios

Toda la comunicación es **HTTP síncrona con JSON** dentro de la red `services`.

| Origen → destino | Llamada | Para qué |
|---|---|---|
| kb-ai → identity | `POST /internal/v1/introspect` | Validar el token del usuario en cada petición (caché de 20 s). |
| tickets → identity | `POST /internal/v1/introspect` | Igual que arriba. |
| tickets → identity | `GET /internal/v1/users?role=support_agent` | Asignación automática al agente con menos carga. |
| tickets → identity | `GET /internal/v1/users/{id}` | Confirmar que el agente existe y está activo al reasignar. |
| kb-ai, tickets → identity | `POST /internal/v1/audit` | Auditoría centralizada y append-only. |
| tickets → kb-ai | `POST /api/v1/ia/sugerir` (con el token del agente) | Sugerencias de IA dentro del ticket. |
| tickets → kb-ai | `POST /api/v1/kb/documentos` (con el token del agente) | Convertir una solución en borrador de conocimiento. |
| todos → registry | `POST register`, `PUT heartbeat`, `GET services/{nombre}` | Registro y descubrimiento. |
| kb-ai → ollama | `POST /api/embed`, `POST /api/chat` | Embeddings y generación local. |

**Autenticación entre servicios:** las rutas `/internal/*` exigen la cabecera
`X-Service-Token` (secreto compartido `INTERNAL_SERVICE_TOKEN`) y el gateway las
bloquea hacia afuera. Cuando tickets llama a kb-ai **en nombre de un usuario**,
reenvía el token de ese usuario para que kb-ai aplique sus propios permisos
(un empleado nunca recibe documentos solo para agentes).

**Fallos:** si identity no responde, kb-ai y tickets devuelven **503** (nunca
acceso libre). Si falla la asignación automática, el ticket queda en estado
`nuevo` para que el supervisor lo asigne. Si kb-ai no responde al crear un
borrador, el ticket se resuelve igual y queda una nota interna.

## 4. Registro y descubrimiento de servicios

1. Al arrancar, cada servicio se registra en `registry` con su nombre, URL
   interna, URL de salud y versión.
2. Cada 10 s envía un **latido**. Sin latido por 30 s, la instancia aparece como `down`.
3. Si el registro se reinicia, el latido recibe 404 y el servicio se registra de nuevo.
4. Para llamar a otro servicio, el cliente pregunta al registro por una instancia
   `up` (**descubrimiento del lado del cliente**, caché de 15 s). Si el registro no
   responde, usa la URL de respaldo configurada (`IDENTITY_URL`, `KB_AI_URL`).

Estado en vivo: `GET http://localhost:8080/api/v1/registro`.

## 5. Punto de entrada común (gateway)

Nginx publica un único puerto (8080) y enruta por prefijo:

| Prefijo | Servicio |
|---|---|
| `/` | frontend |
| `/api/v1/auth`, `/api/v1/admin`, `/api/v1/privacidad` | identity |
| `/api/v1/kb`, `/api/v1/ia` | kb-ai (timeout 240 s por la IA) |
| `/api/v1/solicitudes`, `/api/v1/tickets`, `/api/v1/notificaciones`, `/api/v1/adjuntos` | tickets |
| `/api/v1/registro` | registry (solo GET) |
| `/docs/<servicio>`, `/openapi/<servicio>.json` | documentación de cada servicio |
| `/internal/*`, `/registry/*` | **bloqueado (404)** |

Además añade `X-Request-ID`, cabeceras de seguridad y limita los intentos de
login a 20 por minuto por IP (ráfaga de 10).

## 6. Redes

| Red | Miembros | Internet |
|---|---|---|
| `edge` | gateway, frontend, servicios, registry | sí |
| `services` | identity, kb-ai, tickets, registry | sí |
| `ai` | kb-ai, ollama, ollama-init | sí (solo para descargar modelos) |
| `identity-data` | identity, identity-db | **no** (`internal: true`) |
| `kb-data` | kb-ai, kb-db | **no** |
| `tickets-data` | tickets, tickets-db | **no** |

Prueba: desde el contenedor de tickets, `identity-db` ni siquiera se resuelve por DNS.

## 7. Despliegue independiente

Cada servicio tiene su propio `Dockerfile`, dependencias y migraciones. Al arrancar,
el contenedor aplica **sus** migraciones (`alembic upgrade head`) y luego inicia la API.
Se puede reconstruir y reiniciar uno solo sin tocar a los demás:

```bash
docker compose up -d --build tickets
```

## 8. Decisiones de diseño

| Decisión | Alternativa descartada | Motivo |
|---|---|---|
| Introspección de tokens en identity | Validar el JWT localmente en cada servicio | Las sesiones son revocables (logout, reset de contraseña); solo identity sabe si siguen vivas. La caché de 20 s limita la carga. |
| KB e IA en un mismo servicio | Separar KB y RAG | El RAG necesita leer los chunks con el filtro de roles en SQL; separarlos obligaría a exponer los vectores por la red. |
| Notificaciones dentro de tickets | Servicio de notificaciones | Hoy solo las genera el ciclo de vida del ticket. Se puede extraer cuando haya otros emisores. |
| Registro propio | Consul | Mismo patrón (registro, latido, descubrimiento) con mucho menos peso para el alcance del proyecto. |
| HTTP síncrono | Mensajería (RabbitMQ) | Las interacciones actuales son consultas que necesitan respuesta inmediata. |
| Ollama en contenedor | Ollama instalado en cada PC | Despliegue reproducible; sigue siendo local y privado (red interna). |
