# Cumplimiento de los criterios mínimos de SOA

> El reporte oficial con la plantilla de evaluación está en [`reporte-soa.md`](reporte-soa.md).

Respuesta, punto por punto, a la retroalimentación del documento *TSupport*.

## Tabla de criterios

| Criterio | Antes | Ahora | Evidencia |
|---|---|---|---|
| **Servicios independientes con ámbito propio** | No cumple: un solo `app/main.py` con 5 routers | **Cumple**: 4 servicios por dominio, cada uno con su proceso, código, modelos y dependencias | `services/identity`, `services/kb-ai`, `services/tickets`, `services/registry` |
| **Persistencia propia por servicio** | No cumple: una base con 9 tablas | **Cumple**: 3 bases PostgreSQL, cada una en una red interna exclusiva de su servicio; sin llaves foráneas entre servicios | `compose.yaml` (servicios `*-db`, redes `*-data` con `internal: true`); migraciones propias en `services/*/alembic` |
| **Contratos explícitos** | Parcial: OpenAPI de un monolito | **Cumple**: OpenAPI por servicio, esquemas Pydantic de entrada y salida, contratos internos documentados, y CI que falla si un contrato cambia sin actualizar la documentación | `docs/contratos/*.json`, `services/tickets/app/schemas/tickets.py`, `services/identity/app/api/internal.py`, job `contracts` en CI |
| **Comunicación entre servicios por red** | No cumple: solo backend → Ollama | **Cumple**: 7 interacciones HTTP entre servicios (introspección, agentes, auditoría, sugerencias IA, borradores KB, registro) | `services/*/app/core/*client*.py`, tabla en `docs/arquitectura.md` §3 |
| **Punto de entrada común** | No aplicaba | **Cumple**: gateway Nginx con enrutamiento por prefijo, bloqueo de `/internal`, límite de login y documentación publicada | `infrastructure/gateway/nginx.conf` |
| **Despliegue independiente** | No cumple: 0 Dockerfiles | **Cumple**: Dockerfile por servicio, por el frontend y por el gateway; compose con healthchecks y dependencias; cada contenedor aplica sus propias migraciones | `services/*/Dockerfile`, `frontend/Dockerfile`, `infrastructure/gateway/Dockerfile`, `compose.yaml` |
| **Registro de servicios** | No existía | **Cumple**: servicio `registry` con registro, latido (10 s), expiración (30 s), reinscripción automática y descubrimiento del lado del cliente con respaldo | `services/registry/app/main.py`, `services/*/app/core/registry.py`, `GET /api/v1/registro` |
| **Errores, versionado y docs** | Parcial: sin versión en rutas, 231 líneas de pruebas | **Cumple**: todas las rutas en `/api/v1` (internas en `/internal/v1`), formato de error uniforme, README y `docs/`, 64 pruebas automatizadas y CI por servicio | `services/*/app/core/errors.py`, `README.md`, `docs/`, `.github/workflows/ci.yml` |
| **Seguridad entre servicios** | Parcial: rutas internas sin autenticación | **Cumple**: `X-Service-Token` en `/internal/v1`, CORS restringido al frontend en los 4 servicios, `.env` fuera del repositorio y CI sin secretos (se generan al vuelo) | `services/identity/app/api/internal.py`, `services/*/app/main.py`, `.gitignore`, `docs/evidencia/archivos-versionados.txt` |

Formato de error uniforme (todos los servicios y el gateway):

```json
{ "error": { "code": "conflict", "message": "Transition resuelto -> cancelado is not allowed", "service": "tickets" },
  "detail": "Transition resuelto -> cancelado is not allowed" }
```

## Brechas señaladas y cómo se cerraron

| # | Brecha | Qué se hizo |
|---|---|---|
| 1 | Falta el dominio principal (tickets) | Servicio `tickets`: solicitudes de autoservicio, escalamiento, ciclo de vida de 8 estados con transiciones validadas, prioridad según impacto, SLA, posición en la fila, asignación automática por carga, conversación, notas internas, adjuntos, cierre automático a los 5 días hábiles, reapertura en 10 días, calificación y notificaciones. |
| 2 | Sin arquitectura orientada a servicios | identity y kb-ai separados con base propia y llamadas HTTP; tickets construido como servicio desde el inicio. |
| 3 | Sin contenedorización | Dockerfile por servicio + compose completo (11 contenedores) con healthchecks. |
| 4 | IA protegida solo por sesión | Se mantiene (es correcto) y ahora la sesión se valida en identity, que es el único que sabe si está revocada. |
| 5 | Ollama depende de la máquina local | Ollama corre en contenedor dentro de la red interna `ai`; `ollama-init` descarga los modelos. Sigue siendo local y privado. |
| 6 | Documentación dispersa | README en la raíz y `docs/` con arquitectura, criterios, API, IA, seguridad y desarrollo. `evaluation/` e `infrastructure/` tienen contenido. Se eliminaron `LEEME_PRIMERO.md`, `GUIA_INSTALACION_IA_KB.md` y `ADDITIONAL_ENV_EXAMPLE.txt`. |
| 7 | Rutas personales y notas de chat | Eliminadas junto con `LEEME_PRIMERO.md`. |

## El frontend ya consume la API real

| Archivo | Antes | Ahora |
|---|---|---|
| `authService.ts` | Cuenta simulada en `localStorage` | identity (`/api/v1/auth/*`), aviso de privacidad guardado en identity |
| `ticketService.ts` | Tickets y solicitudes en `localStorage` con datos de ejemplo | tickets (`/api/v1/solicitudes`, `/api/v1/tickets`); adjuntos subidos al servidor |
| `notificationService.ts` | Avisos de ejemplo y preferencias en `localStorage` | tickets (`/api/v1/notificaciones`); ARCO en identity |
| `aiService.ts` | Base de respuestas de ejemplo | kb-ai (`/api/v1/ia/sugerir`) y tickets → kb-ai |
| Portal de soporte | Tickets y artículos en `localStorage`, archivos en IndexedDB | tickets y kb-ai; búsqueda semántica real con pgvector |

En el navegador solo quedan el **token de sesión** (`sessionStorage`) y dos
preferencias de interfaz (recordar el correo y el borrador del formulario de
solicitud), que no son datos del negocio.

## Prueba de punta a punta

Flujo verificado en navegador con el sistema completo levantado con
`docker compose`: el empleado crea una solicitud con un adjunto y recibe
sugerencias citadas. Después la escala y el ticket se asigna solo al agente con
menos carga. El agente inicia la atención, consulta la IA dentro del ticket y
pide información. El empleado responde y el ticket regresa a "En proceso". El
agente lo resuelve guardando la solución como borrador de conocimiento, y el
empleado lo confirma y lo cierra. El supervisor ve el nuevo borrador en la base
de conocimiento y la auditoría de los tres servicios en identity.
