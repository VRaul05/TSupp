# Guía de desarrollo

## Levantar todo

```bash
cp .env.example .env        # y cambia los valores
docker compose up -d --build
docker compose ps           # todo debe estar "healthy"
docker compose logs -f tickets
```

Reconstruir **solo un servicio** después de un cambio:

```bash
docker compose up -d --build kb-ai
```

Borrar todo, incluidas las bases (⚠ se pierden los datos):

```bash
docker compose down -v
```

## Trabajar en un servicio sin Docker

Cada servicio es un proyecto Python independiente:

```bash
cd services/tickets
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt        # Windows: .venv\Scripts\pip
.venv/bin/python -m pytest -q
```

Para correrlo contra el resto del sistema en Docker, expón temporalmente su base
con un `compose.override.yaml` (ignorado por Git) y define `DATABASE_URL`,
`INTERNAL_SERVICE_TOKEN` e `IDENTITY_URL` en `services/<servicio>/.env`.

## Frontend en modo desarrollo

Con el sistema levantado en Docker:

```bash
cd frontend
npm ci
npm run dev        # http://localhost:5173 → /api se redirige al gateway :8080
```

En Windows, si PowerShell bloquea `npm`, usa `npm.cmd ci` y `npm.cmd run dev`, o
ejecuta `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Migraciones (una cadena por servicio)

```bash
cd services/tickets
DATABASE_URL=... python -m alembic revision --autogenerate -m "descripción"
python -m alembic upgrade head
python -m alembic check         # el CI falla si los modelos y migraciones no coinciden
```

Los contenedores aplican sus migraciones al arrancar.

## Contratos

Si cambias una ruta o un esquema, regenera los contratos y súbelos:

```bash
python infrastructure/scripts/export_contracts.py
```

El CI ejecuta `--check` y falla si el contrato cambió sin actualizar `docs/contratos/`.

## Reglas del proyecto

- Un servicio **nunca** importa código de otro ni lee su base de datos: se comunica por HTTP.
- Las rutas públicas llevan `/api/v1`; las internas, `/internal/v1` con `X-Service-Token`.
- Los errores usan `HTTPException`: el manejador común los convierte al formato uniforme.
- Toda ruta nueva necesita prueba. Las pruebas de tickets e identity usan SQLite y
  dobles de los otros servicios; las de kb-ai que usan pgvector necesitan `TEST_DATABASE_URL`.

## Problemas comunes

| Síntoma | Causa y solución |
|---|---|
| `Virtualization is disabled in firmware` | Activa Intel VT-x o AMD-V en el BIOS. |
| `docker compose` no responde | Docker Desktop no está abierto. |
| `INTERNAL_SERVICE_TOKEN must contain at least 32 bytes` | Usa un secreto más largo en `.env`. |
| La IA responde "No encontré información…" | Faltan documentos autorizados: autorízalos como supervisor. |
| 503 en `/api/v1/ia/sugerir` | Ollama no está listo o faltan modelos: `docker compose logs ollama-init`. |
| `kb-ai` tarda en estar *healthy* la primera vez | Espera a que `ollama-init` termine de descargar los modelos. |
| Ya tengo Ollama instalado en la computadora | `docker compose -f compose.yaml -f compose.host-ollama.yaml up -d --build` (necesita `bge-m3` y `qwen3:4b-instruct`). |
| La primera respuesta de la IA tarda mucho | El modelo se está cargando en memoria; las siguientes son más rápidas. |
