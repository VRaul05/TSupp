# TSupp · Mesa de ayuda de TI e instalaciones con IA local

TSupp atiende las solicitudes de soporte de los empleados. Primero intenta
resolverlas por autoservicio con un asistente de IA que **solo usa documentos
institucionales autorizados** y corre **localmente** (Ollama). Si no se
resuelve, crea un ticket, lo asigna al técnico con menos carga y da seguimiento
hasta su cierre.

El sistema está construido con una **arquitectura orientada a servicios (SOA)**:
cuatro servicios independientes, cada uno con su propia base de datos, que se
comunican por HTTP y se publican detrás de un gateway.

```mermaid
flowchart LR
    U[Navegador] -->|:8080| GW[gateway<br/>Nginx]
    GW --> FE[frontend<br/>React]
    GW -->|/api/v1/auth, admin, privacidad| ID[identity]
    GW -->|/api/v1/kb, ia| KB[kb-ai]
    GW -->|/api/v1/solicitudes, tickets,<br/>notificaciones, adjuntos| TK[tickets]
    GW -->|/api/v1/registro| RG[registry]

    KB -- introspección de token / auditoría --> ID
    TK -- introspección / agentes / auditoría --> ID
    TK -- sugerencias IA / borradores KB --> KB
    ID & KB & TK -. registro + latido .-> RG

    ID --- IDB[(identity-db<br/>PostgreSQL)]
    KB --- KDB[(kb-db<br/>PostgreSQL + pgvector)]
    TK --- TDB[(tickets-db<br/>PostgreSQL)]
    KB --> OL[ollama<br/>bge-m3 · qwen3:4b-instruct]
```

| Servicio | Responsabilidad | Base de datos |
|---|---|---|
| **identity** | Inicio de sesión (JWT + sesiones revocables), cuentas y roles, aviso de privacidad, derechos ARCO, auditoría central | `identity-db` |
| **kb-ai** | Base de conocimiento versionada, autorización de documentos, búsqueda semántica y sugerencias RAG con Ollama | `kb-db` (pgvector) |
| **tickets** | Solicitudes de autoservicio, ciclo de vida del ticket, asignación, adjuntos y notificaciones | `tickets-db` |
| **registry** | Registro y descubrimiento de servicios (latido cada 10 s) | en memoria |
| **gateway** | Punto de entrada único, enrutamiento, bloqueo de rutas internas, límite de intentos de login | — |
| **frontend** | Portal del empleado (`/`) y consola de soporte (`/soporte`) con panel de control, usuarios, datos y subida de archivos para el supervisor | — |
| **ollama** | Modelos de IA locales; ningún dato sale de la red interna | volumen de modelos |

## Puesta en marcha (5 minutos + descarga de modelos)

Requisitos: **Docker Desktop** (con la virtualización activada en el BIOS) y Git.

```bash
git clone https://github.com/VRaul05/TSupp.git
cd TSupp
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
# Edita .env: cambia todos los valores "cambia-esto"
docker compose up -d --build
```

La primera vez, `ollama-init` descarga los modelos (≈3.7 GB). Puedes seguir el
avance con `docker compose logs -f ollama-init`. Cuando `docker compose ps`
muestre todo **healthy**:

| URL | Qué es |
|---|---|
| http://localhost:8080 | Portal del empleado |
| http://localhost:8080/soporte | Consola de soporte (agentes y supervisores) |
| http://localhost:8080/docs/ | Contratos OpenAPI de cada servicio |
| http://localhost:8080/api/v1/registro | Servicios registrados y su estado |

Cuentas iniciales (definidas en `.env`):

| Rol | Correo | Contraseña |
|---|---|---|
| Supervisor | `BOOTSTRAP_SUPERVISOR_EMAIL` | `BOOTSTRAP_SUPERVISOR_PASSWORD` |
| Agentes | `agente@<dominio>`, `tecnico@<dominio>` | `DEMO_USERS_PASSWORD` |
| Empleado | `empleado@<dominio>` | `DEMO_USERS_PASSWORD` |

**Activar la IA:** los 9 artículos G-04 se importan como **borradores**. Entra a
la consola de soporte como supervisor → *Conocimiento* → abre cada artículo →
**Autorizar**. Sin documentos autorizados, la IA responde que no tiene información.

¿Ya tienes Ollama instalado en tu computadora (con `bge-m3` y `qwen3:4b-instruct`)?
Usa el archivo de sobreescritura, que apaga el contenedor de Ollama y apunta kb-ai a tu
instalación:

```bash
docker compose -f compose.yaml -f compose.host-ollama.yaml up -d --build
```

## Administración (supervisor)

En `http://localhost:8080/soporte` el supervisor entra directo al **Panel de control**:

| Pantalla | Qué hace | Servicio dueño de los datos |
|---|---|---|
| Panel de control | Tickets abiertos, SLA vencido, resolución, calificación, autoservicio, uso de la IA, carga por agente y estado de los servicios | tickets, kb-ai, identity, registry (cada panel por separado) |
| Usuarios | Alta individual, **importación por CSV** (`nombre,correo,rol[,contraseña]`), cambio de rol, activar/desactivar y contraseña temporal | identity |
| Datos | Consulta de solo lectura de usuarios, tickets, documentos, auditoría y uso de la IA, con exportación a CSV | el dueño de cada tabla, siempre por su API |
| Conocimiento → Subir archivos | Sube `.md`, `.txt`, `.pdf` o `.docx`; se convierte en artículo y, si el supervisor lo autoriza, **alimenta a la IA** de inmediato | kb-ai |

Para revisar las tablas directamente está **Adminer**, solo en esta computadora:
`docker compose --profile admin-db up -d adminer` → http://127.0.0.1:8081.

## Acceso desde otras redes (Cloudflare Tunnel)

El túnel sale de tu computadora hacia Cloudflare: no se abren puertos del router y
solo se publica el gateway.

```bash
# URL temporal gratis, sin cuenta (cambia en cada reinicio)
docker compose --profile tunel-rapido up -d
docker compose logs tunel-rapido | grep trycloudflare.com

# URL fija con tu dominio: CLOUDFLARE_TUNNEL_TOKEN y PUBLIC_URL en .env
docker compose --profile tunel up -d
```

En la misma red local (misma Wi-Fi) también se entra con `http://<IP-de-la-PC>:8080`.
Antes de publicar: `SEED_DEMO_USERS=false` y contraseñas reales en `.env`.

## Reporte de cumplimiento SOA

El reporte de evaluación está en [`docs/reporte-soa.md`](docs/reporte-soa.md) y la
evidencia de ejecución en [`docs/evidencia/`](docs/evidencia/). Para regenerarla con el
sistema levantado:

```bash
bash infrastructure/scripts/collect_evidence.sh "<DEMO_USERS_PASSWORD>"
python infrastructure/scripts/check_table_ownership.py
```

## Estructura del repositorio

```
compose.yaml                 Sistema completo (gateway, 4 servicios, 3 bases, Ollama;
                             perfiles opcionales: tunel-rapido, tunel, admin-db)
compose.host-ollama.yaml     Variante: usar el Ollama instalado en la computadora
.env.example                 Configuración de despliegue
services/
  identity/                  Autenticación, cuentas, privacidad, auditoría
  kb-ai/                     Base de conocimiento + RAG (incluye knowledgebase/ y dataset)
  tickets/                   Solicitudes, tickets, adjuntos, notificaciones
  registry/                  Registro de servicios
frontend/                    React + Vite (Dockerfile con Nginx)
infrastructure/
  gateway/                   Nginx: punto de entrada único
  scripts/export_contracts.py  Exporta/verifica los contratos OpenAPI
docs/                        Arquitectura, criterios SOA, API, seguridad, desarrollo
  contratos/                 OpenAPI de cada servicio (generado y verificado en CI)
evaluation/                  Evaluación del RAG contra el dataset de 112 preguntas
.github/workflows/ci.yml     CI por servicio, migraciones, contratos, frontend, Docker
```

Cada servicio tiene su `Dockerfile`, `requirements.txt`, migraciones Alembic
propias y pruebas propias.

## Pruebas

```bash
cd services/identity && pip install -r requirements-dev.txt && pytest -q   # 24 pruebas
cd services/tickets  && pip install -r requirements-dev.txt && pytest -q   # 20 pruebas
cd services/registry && pip install -r requirements-dev.txt && pytest -q   # 7 pruebas
cd services/kb-ai    && pip install -r requirements-dev.txt && pytest -q   # 29 (5 requieren TEST_DATABASE_URL)
cd frontend && npm ci && npm run build && npm run lint
```

## Documentación

- [Arquitectura](docs/arquitectura.md): servicios, datos, comunicación, redes y decisiones.
- [Cumplimiento de criterios SOA](docs/criterios-soa.md): cada criterio con su evidencia.
- [API](docs/api.md): rutas públicas e internas, versionado y formato de errores.
- [IA y base de conocimiento](docs/ia-y-conocimiento.md): ciclo de vida de documentos, RAG y evaluación.
- [Seguridad](docs/seguridad.md): autenticación, roles, aislamiento, privacidad.
- [Desarrollo](docs/desarrollo.md): trabajar en un servicio, migraciones, contratos y Windows.

## Limitaciones conocidas

- Cuentas institucionales administradas por TSupp; **no hay integración SSO/LDAP**
  (el SRS no identifica el proveedor institucional).
- El restablecimiento de contraseña requiere configurar SMTP institucional.
- Los umbrales de confianza del RAG aún no están calibrados (ver `evaluation/`).
- Los archivos subidos a la base de conocimiento se guardan como texto (Markdown); el
  archivo original no se conserva. Los PDF escaneados (imagen) no tienen texto que extraer.
- El túnel rápido de Cloudflare es para demostraciones: URL temporal y límite de
  200 peticiones simultáneas. Para uso continuo, el túnel con dominio propio.
- Sin GPU, cada respuesta de la IA tarda de 10 a 60 s.
