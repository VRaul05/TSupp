"""Criterio 2: comprueba que ningún servicio consulta tablas de otro servicio.

1. Lee las tablas que DECLARA cada servicio en sus modelos (__tablename__).
2. Busca en el código de cada servicio (app/, scripts/, alembic/) cualquier
   mención de una tabla que pertenece a OTRO servicio: en SQL crudo
   (FROM/JOIN/INTO/UPDATE <tabla>) o en llaves foráneas ("<tabla>.").
Sale con código 1 si encuentra alguna. Uso: python infrastructure/scripts/check_table_ownership.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "services"
SERVICES = ["identity", "kb-ai", "tickets"]


def py_files(service: str):
    for folder in ("app", "scripts", "alembic"):
        yield from (ROOT / service / folder).rglob("*.py")


owned: dict[str, set[str]] = {}
for service in SERVICES:
    tables = set()
    for path in py_files(service):
        tables |= set(re.findall(r'__tablename__\s*=\s*"([a-z_]+)"', path.read_text(encoding="utf-8")))
    owned[service] = tables

violations = []
for service in SERVICES:
    foreign = {t: owner for owner, ts in owned.items() if owner != service for t in ts}
    for path in py_files(service):
        text = path.read_text(encoding="utf-8")
        for table, owner in foreign.items():
            patterns = [rf"\b(FROM|JOIN|INTO|UPDATE)\s+{table}\b", rf'ForeignKey\(\s*"{table}\.', rf'"{table}\.\w+"']
            for pattern in patterns:
                for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                    line = text.count("\n", 0, match.start()) + 1
                    violations.append(f"{path.relative_to(ROOT.parent)}:{line} usa '{table}' (dueño: {owner})")

for service in SERVICES:
    print(f"{service:9} es dueño de: {', '.join(sorted(owned[service]))}")
print()
if violations:
    print("Consultas a tablas ajenas encontradas:")
    print("\n".join(violations))
    sys.exit(1)
print("Resultado: 0 consultas a tablas de otro servicio.")
