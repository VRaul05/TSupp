#!/bin/sh
# Arranque del contenedor: migraciones → importación inicial de borradores → API.
set -e
python -m alembic upgrade head
python -m scripts.bootstrap
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'
