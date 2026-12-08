# API de TSupp

Todas las rutas públicas pasan por el gateway (`http://localhost:8080`) y llevan
la versión en el prefijo: **`/api/v1`**. La documentación interactiva de cada
servicio está en `http://localhost:8080/docs/<servicio>` y el contrato completo en
`docs/contratos/<servicio>.json` (generado y verificado en CI).

Autenticación: `Authorization: Bearer <token>` obtenido en `POST /api/v1/auth/login`.

## identity

| Método | Ruta | Quién | Descripción |
|---|---|---|---|
| POST | `/api/v1/auth/login` | público | Devuelve el JWT. 5 intentos fallidos → bloqueo de 15 min. |
| GET | `/api/v1/auth/me` | autenticado | Perfil, rol y si aceptó el aviso de privacidad. |
| POST | `/api/v1/auth/me/privacidad` | autenticado | Registra la aceptación del aviso. |
| POST | `/api/v1/auth/logout` | autenticado | Revoca la sesión. |
| POST | `/api/v1/auth/password-reset/request` · `/confirm` | público | Restablecimiento por correo (requiere SMTP). |
| POST/GET/PATCH | `/api/v1/admin/users` | supervisor | Alta, listado, cambio de rol y desactivación de cuentas. |
| GET | `/api/v1/admin/audit` | supervisor | Bitácora de auditoría de todos los servicios. |
| POST | `/api/v1/privacidad/arco` | autenticado | Solicitud de derechos ARCO; devuelve folio. |

### Administración (solo supervisor)

| Método y ruta | Descripción |
|---|---|
| `POST /api/v1/admin/users/importar` | Alta masiva desde CSV (`nombre,correo,rol[,contraseña]`); con `dry_run: true` solo valida. Devuelve contraseñas temporales una sola vez |
| `POST /api/v1/admin/users/{id}/contrasena-temporal` | Genera una contraseña temporal y desbloquea la cuenta |
| `GET /api/v1/admin/users/estadisticas` | Usuarios por rol, activos e inicios de sesión de 7 días |

## kb-ai

| Método | Ruta | Quién | Descripción |
|---|---|---|---|
| GET | `/api/v1/kb/documentos` | autenticado | Lista (empleado: solo autorizados y permitidos para su rol). |
| GET | `/api/v1/kb/documentos/{id}/versiones` | agente, supervisor | Historial de versiones. |
| GET | `/api/v1/kb/documentos/{id}/versiones/{n}` | autenticado | Contenido de una versión. |
| POST | `/api/v1/kb/documentos` | agente, supervisor | Nuevo borrador. |
| POST | `/api/v1/kb/documentos/{id}/versiones` | agente, supervisor | Nueva versión (borrador). |
| POST | `/api/v1/kb/documentos/{id}/autorizar` · `/revocar` | supervisor | Genera o retira los embeddings. |
| GET | `/api/v1/kb/buscar?q=` | autenticado | Búsqueda semántica (pgvector) en documentos autorizados. |
| POST | `/api/v1/ia/sugerir` | autenticado | Sugerencias RAG con fuentes citadas. |

### Archivos, indicadores y uso de la IA

| Método y ruta | Rol | Descripción |
|---|---|---|
| `POST /api/v1/kb/documentos/archivo` | agente, supervisor | Multipart: `archivo` (.md, .txt, .pdf, .docx; máx. 10 MB), `titulo`, `categoria`, `roles`, `autorizar` (solo supervisor). Crea el artículo y, si se autoriza, genera los vectores |
| `GET /api/v1/kb/estadisticas` | agente, supervisor | Documentos por estado, fragmentos y respuestas de la IA de 14 días |
| `GET /api/v1/ia/invocaciones` | supervisor | Bitácora de uso de la IA (sin el texto de las preguntas) |

## tickets

| Método | Ruta | Quién | Descripción |
|---|---|---|---|
| POST/GET | `/api/v1/solicitudes` | empleado | Crear y listar solicitudes propias. |
| GET | `/api/v1/solicitudes/{INC-n}` | empleado | Detalle. |
| POST | `/api/v1/solicitudes/{INC-n}/resuelta` · `/feedback` | empleado | Resuelta por autoservicio y calificación. |
| POST | `/api/v1/solicitudes/{INC-n}/escalar` | empleado | Crea el ticket y lo asigna (idempotente). |
| POST | `/api/v1/solicitudes/{INC-n}/adjuntos` | empleado | Sube archivos (multipart, campo `files`). |
| GET | `/api/v1/tickets` | todos | Empleado: propios · agente: asignados · supervisor: todos. |
| POST | `/api/v1/tickets` | agente, supervisor | Registro directo por soporte. |
| GET/PATCH | `/api/v1/tickets/{TK-n}` | según rol | Detalle / clasificación, prioridad y respuestas del formulario. |
| GET | `/api/v1/tickets/agentes` | supervisor | Agentes con su carga actual. |
| POST | `/api/v1/tickets/{TK-n}/asignar` | supervisor | Asignar o reasignar. |
| POST | `/api/v1/tickets/{TK-n}/estado` | agente, supervisor | Iniciar o retomar la atención. |
| POST | `/api/v1/tickets/{TK-n}/solicitar-info` · `/resolver` · `/escalar` | agente, supervisor | Acciones de soporte. |
| GET | `/api/v1/tickets/{TK-n}/sugerencias` | agente, supervisor | IA dentro del ticket (tickets → kb-ai). |
| POST | `/api/v1/tickets/{TK-n}/comentarios` | según rol | Mensaje o nota interna (`internal: true`). |
| PATCH/DELETE | `/api/v1/tickets/{TK-n}/comentarios/{id}` | autor | Editar o borrar su nota interna (15 min). |
| POST | `/api/v1/tickets/{TK-n}/confirmar` · `/reabrir` · `/calificar` · `/cancelar` | empleado | Acciones del solicitante. |
| POST | `/api/v1/tickets/{TK-n}/adjuntos` | según rol | Sube archivos (opcional `?event_id=`). |
| GET | `/api/v1/adjuntos/{id}` | según rol | Descarga con las mismas reglas de visibilidad. |
| GET | `/api/v1/notificaciones` | autenticado | Avisos del usuario. |
| POST | `/api/v1/notificaciones/{id}/leida` · `/leer-todas` | autenticado | Marcar como leídas. |
| GET/PUT | `/api/v1/notificaciones/preferencias` | autenticado | Preferencias de aviso. |

### Ciclo de vida del ticket

```mermaid
stateDiagram-v2
    [*] --> nuevo
    nuevo --> asignado: asignar (automático o supervisor)
    asignado --> en_proceso: iniciar
    en_proceso --> en_espera_usuario: solicitar información
    en_espera_usuario --> en_proceso: el empleado responde
    en_proceso --> resuelto: registrar solución
    en_espera_usuario --> resuelto
    asignado --> escalado: escalar
    en_proceso --> escalado
    escalado --> asignado: el supervisor reasigna
    resuelto --> cerrado: el empleado confirma / 5 días hábiles
    resuelto --> en_proceso: reabrir
    cerrado --> en_proceso: reabrir (≤ 10 días)
    nuevo --> cancelado
    asignado --> cancelado
    en_proceso --> cancelado
    en_espera_usuario --> cancelado
```

Una transición no permitida responde **409**.

### Indicadores

| Método y ruta | Rol | Descripción |
|---|---|---|
| `GET /api/v1/tickets/estadisticas` | supervisor | Abiertos, SLA vencido, por estado/prioridad/categoría, resolución promedio, calificación, carga por agente y tasa de autoservicio |

## registry

| Método | Ruta | Quién | Descripción |
|---|---|---|---|
| GET | `/api/v1/registro` (gateway) | público | Servicios registrados y su estado. |
| POST | `/registry/v1/register` | servicios | Registro (cabecera `X-Service-Token`). |
| PUT | `/registry/v1/heartbeat/{nombre}/{instancia}` | servicios | Latido. |
| DELETE | `/registry/v1/deregister/{nombre}/{instancia}` | servicios | Baja al apagarse. |
| GET | `/registry/v1/services/{nombre}` | servicios | Descubrimiento. |

## API interna (solo entre servicios)

Prefijo `/internal/v1`, cabecera obligatoria `X-Service-Token`, **bloqueada en el gateway**.

| Servicio | Ruta | Usada por |
|---|---|---|
| identity | `POST /internal/v1/introspect` `{token}` → `{active, user}` | kb-ai, tickets |
| identity | `GET /internal/v1/users?role=` | tickets |
| identity | `GET /internal/v1/users/{id}` | tickets |
| identity | `POST /internal/v1/audit` `{actor_id, action, target, source_service}` | kb-ai, tickets |

## Errores

| Código | `error.code` | Cuándo |
|---|---|---|
| 401 | `unauthorized` | Falta el token, expiró o fue revocado |
| 403 | `forbidden` | El rol no permite la acción |
| 404 | `not_found` | No existe o no es visible para el usuario |
| 409 | `conflict` | Transición de estado no permitida o recurso duplicado |
| 413 | `payload_too_large` | Más de 5 archivos o más de 10 MB |
| 422 | `validation_error` | Datos inválidos; `error.fields` lista los campos |
| 429 | `too_many_requests` | Límite de intentos de login en el gateway |
| 503 | `service_unavailable` | Otro servicio (identity, kb-ai u Ollama) no responde |
