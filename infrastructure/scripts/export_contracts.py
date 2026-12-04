"""Exporta el contrato OpenAPI de cada servicio a docs/contratos/<servicio>.json.

Uso (desde la raíz del repositorio, con las dependencias de cada servicio instaladas):
    python infrastructure/scripts/export_contracts.py          # escribe los archivos
    python infrastructure/scripts/export_contracts.py --check  # falla si el contrato cambió sin actualizar docs/

Cada servicio se importa en un proceso aparte (son aplicaciones independientes).
"""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "contratos"
DUMMY_ENV = {
    "DATABASE_URL": "sqlite+pysqlite:///:memory:",
    # Secretos aleatorios de un solo uso: ningún secreto queda escrito en el repositorio.
    "JWT_SECRET": secrets.token_urlsafe(48),
    "INTERNAL_SERVICE_TOKEN": secrets.token_urlsafe(48),
    "INSTITUTIONAL_EMAIL_DOMAIN": "example.org",
    "REGISTRY_URL": "",
    "SERVICE_URL": "http://service.invalid",
    "FRONTEND_ORIGIN": "http://frontend.invalid",
    "PASSWORD_RESET_BASE_URL": "http://frontend.invalid/reset-password",
    "IDENTITY_URL": "http://identity.invalid",
    "KB_AI_URL": "http://kb-ai.invalid",
    "TSUPP_OLLAMA_URL": "http://ollama:11434",
}
SERVICES = ["identity", "kb-ai", "tickets", "registry"]
CODE = "import json; from app.main import app; print(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True))"


def export(service: str) -> str:
    result = subprocess.run([sys.executable, "-c", CODE], cwd=ROOT / "services" / service,
                            env={**os.environ, **DUMMY_ENV}, capture_output=True, text=True, check=True)
    return result.stdout


def main() -> int:
    check = "--check" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    stale = []
    for service in SERVICES:
        contract = export(service)
        target = OUT / f"{service}.json"
        if check:
            if not target.exists() or target.read_text(encoding="utf-8") != contract:
                stale.append(service)
        else:
            target.write_text(contract, encoding="utf-8")
            paths = len(json.loads(contract)["paths"])
            print(f"  {service}: {paths} rutas → {target.relative_to(ROOT)}")
    if stale:
        print("Contratos desactualizados:", ", ".join(stale), "→ ejecuta export_contracts.py y súbelos")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
