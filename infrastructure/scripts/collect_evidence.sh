#!/usr/bin/env bash
# Recolecta la evidencia verificable del reporte SOA (docs/reporte-soa.md).
# Requisitos: el sistema levantado (docker compose up -d) y las cuentas de demostración.
#   bash infrastructure/scripts/collect_evidence.sh "<DEMO_USERS_PASSWORD>"
# Escribe los resultados en docs/evidencia/.
set -uo pipefail
cd "$(dirname "$0")/../.."
PASS="${1:?Uso: collect_evidence.sh <contraseña de las cuentas demo>}"
# Windows (Git Bash): el .env editado con el Bloc de notas puede traer \r; Python puede llamarse "python".
DOMAIN="$(grep -E '^INSTITUTIONAL_EMAIL_DOMAIN=' .env | cut -d= -f2 | tr -d '\r')"
PORT="$(grep -E '^GATEWAY_PORT=' .env | cut -d= -f2 | tr -d '\r')"; PORT="${PORT:-8080}"
if python3 -c 'pass' >/dev/null 2>&1; then PY=python3; else PY=python; fi
export PYTHONIOENCODING=utf-8
G="http://localhost:${PORT}"
OUT=docs/evidencia
if ! curl -s -m 5 "$G/api/v1/health" | grep -q ok; then
  echo "El gateway no responde en $G. Levanta el sistema (docker compose up -d) y espera a que todo esté healthy." >&2; exit 1
fi
mkdir -p "$OUT"
login() { curl -s -X POST "$G/api/v1/auth/login" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$1@${DOMAIN}\",\"password\":\"${PASS}\"}" | $PY -c 'import sys,json;print(json.load(sys.stdin)["access_token"])'; }
section() { printf '\n## %s\n\n```\n' "$1"; }
endsec() { printf '```\n'; }

{
echo "# Evidencia de ejecución"
echo
echo "Generado con \`infrastructure/scripts/collect_evidence.sh\` el $(date '+%Y-%m-%d %H:%M %Z') sobre el commit \`$(git rev-parse --short HEAD)\`."

section "C1/C6 · Contenedores del sistema (docker compose ps)"
docker compose ps --format 'table {{.Service}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'
endsec

section "C2 · Una base por servicio: bases y tablas de cada una"
for svc in identity:identity:identity-db kb-ai:kbai:kb-db tickets:tickets:tickets-db; do
  IFS=: read -r name db container <<<"$svc"
  echo "[$container] base '$db':"
  docker compose exec -T "$container" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select string_agg(tablename, '"'"', '"'"' order by tablename) from pg_tables where schemaname='"'"'public'"'"'"' 
done
endsec

section "C2/C9 · Aislamiento de red: tickets no puede ni resolver la base de identity"
docker compose exec -T tickets python -c "
import socket
for host in ('identity-db', 'kb-db', 'tickets-db'):
    try:
        socket.getaddrinfo(host, 5432); print(host, '→ alcanzable')
    except OSError:
        print(host, '→ NO alcanzable (otra red)')"
endsec

section "C2 · Búsqueda de consultas a tablas ajenas (resultado esperado: ninguna)"
$PY infrastructure/scripts/check_table_ownership.py
endsec

section "C3 · Contratos servidos por el gateway"
for s in identity kb-ai tickets registry; do
  printf '%-9s /docs/%-9s → %s   /openapi/%s.json → %s\n' "$s" "$s" \
    "$(curl -s -o /dev/null -w '%{http_code}' "$G/docs/$s")" "$s" \
    "$(curl -s -o /dev/null -w '%{http_code}' "$G/openapi/$s.json")"
done
endsec

section "C4/C7 · Registro de servicios (GET /api/v1/registro)"
curl -s "$G/api/v1/registro" | $PY -c '
import sys, json
d = json.load(sys.stdin)
for name, inst in d["services"].items():
    for i in inst:
        print("%-9s %-22s %-5s último latido hace %s s" % (name, i["url"], i["status"], i["seconds_since_heartbeat"]))'
endsec

SUP=$(login supervisor 2>/dev/null || true)
EMP=$(login empleado)
AG=$(login agente)

section "C5/C9 · Rutas internas NO publicadas por el gateway"
printf 'POST /internal/v1/introspect      → %s\n' "$(curl -s -o /dev/null -w '%{http_code}' -X POST "$G/internal/v1/introspect")"
printf 'GET  /internal/v1/users           → %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "$G/internal/v1/users")"
printf 'POST /registry/v1/register        → %s\n' "$(curl -s -o /dev/null -w '%{http_code}' -X POST "$G/registry/v1/register")"
echo "Puertos publicados al anfitrión (solo el gateway):"
docker compose ps --format '{{.Service}} {{.Ports}}' | grep -- '->' || true
endsec

section "C9 · Llamada interna sin X-Service-Token desde la red de servicios → 401"
docker compose exec -T tickets python -c "
import urllib.request, urllib.error
try:
    urllib.request.urlopen(urllib.request.Request('http://identity:8000/internal/v1/users'), timeout=5)
except urllib.error.HTTPError as e:
    print('GET identity:8000/internal/v1/users sin token →', e.code, e.read().decode()[:120])"
endsec

section "C9 · La IA no responde sin credenciales"
printf 'POST /api/v1/ia/sugerir sin token → '; curl -s -w ' (%{http_code})\n' -X POST "$G/api/v1/ia/sugerir" -H 'Content-Type: application/json' -d '{"pregunta":"¿Cómo reporto una falla?"}'
endsec

section "C9 · CORS restringido: origen ajeno no recibe Access-Control-Allow-Origin"
docker compose exec -T tickets python -c "
import urllib.request
for origin in ('http://localhost:${PORT}', 'http://sitio-ajeno.example'):
    req = urllib.request.Request('http://tickets:8000/api/v1/tickets', method='OPTIONS',
          headers={'Origin': origin, 'Access-Control-Request-Method': 'GET'})
    try: r = urllib.request.urlopen(req, timeout=5); h = r.headers
    except Exception as e: h = e.headers
    print(f'{origin:32} → Access-Control-Allow-Origin: {h.get(\"access-control-allow-origin\")}')"
endsec

section "C8 · Formato de error común (401, 403, 404, 409, 422)"
echo "401: $(curl -s "$G/api/v1/tickets")"
echo "403: $(curl -s -X POST "$G/api/v1/solicitudes" -H "Authorization: Bearer $AG" -H 'Content-Type: application/json' -d '{"category":"ti","title":"Prueba","description":"Descripción de prueba suficiente"}')"
echo "404: $(curl -s "$G/api/v1/tickets/TK-999999" -H "Authorization: Bearer $EMP")"
echo "422: $(curl -s -X POST "$G/api/v1/solicitudes" -H "Authorization: Bearer $EMP" -H 'Content-Type: application/json' -d '{"category":"x"}' | cut -c1-260)…"
R=$(curl -s -X POST "$G/api/v1/solicitudes" -H "Authorization: Bearer $EMP" -H 'Content-Type: application/json' -d '{"category":"ti","title":"Evidencia de error 409","description":"Solicitud creada para mostrar el error 409."}' | $PY -c 'import sys,json;print(json.load(sys.stdin)["id"])')
curl -s -o /dev/null -X POST "$G/api/v1/solicitudes/$R/resuelta" -H "Authorization: Bearer $EMP"
echo "409: $(curl -s -X POST "$G/api/v1/solicitudes/$R/resuelta" -H "Authorization: Bearer $EMP")"
endsec

section "C4 · Degradación controlada: identity apagado → kb-ai y tickets responden 503 (nunca acceso libre)"
docker compose stop identity >/dev/null 2>&1; sleep 25   # espera a que expire la caché de introspección (20 s)
printf 'GET  /api/v1/kb/documentos  → '; curl -s -w ' (%{http_code})\n' "$G/api/v1/kb/documentos" -H "Authorization: Bearer $EMP"
printf 'GET  /api/v1/tickets        → '; curl -s -w ' (%{http_code})\n' "$G/api/v1/tickets" -H "Authorization: Bearer $EMP"
printf 'POST /api/v1/auth/login     → '; curl -s -w ' (%{http_code})\n' -X POST "$G/api/v1/auth/login" -H 'Content-Type: application/json' -d '{"email":"a@b.c","password":"x"}'
docker compose start identity >/dev/null 2>&1
endsec

section "C4 · Timeouts configurados en los clientes HTTP entre servicios"
grep -rn "timeout=" services/*/app/core/*.py | sed 's/^/  /'
endsec

section "C9 · Archivos versionados: no hay .env ni secretos"
echo "Archivos .env versionados: $(git ls-files | grep -cE '(^|/)\.env$')"
git ls-files | grep -E '\.env' || true
echo "Archivos versionados en total: $(git ls-files | wc -l)"
endsec
} > "$OUT/ejecucion.md" 2>&1

git ls-files > "$OUT/archivos-versionados.txt"
echo "Evidencia escrita en $OUT/ejecucion.md y $OUT/archivos-versionados.txt"
