"""Evaluación del asistente RAG contra el dataset G-04 (112 preguntas).

Hace las preguntas al sistema REAL a través del gateway, con el rol que indica
cada pregunta (empleado / agente / supervisor), y mide:

  - cobertura:      % de preguntas que DEBEN responderse y obtuvieron respuesta
  - abstención:     % de preguntas que NO deben responderse y el sistema se abstuvo
  - acierto de cita: % de respuestas cuya fuente citada está en articulos_relevantes
  - latencia media por respuesta

Requisitos: el sistema levantado (docker compose up) y los documentos autorizados.
Uso:
    python evaluation/run_rag_eval.py --password "<contraseña demo>" [--limite 20]
El resultado se guarda en evaluation/resultados/<fecha>.json y .md
"""
import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "services" / "kb-ai" / "knowledgebase" / "eval" / "dataset_evaluacion.json"
OUT = Path(__file__).resolve().parent / "resultados"
ACCOUNTS = {"empleado": "empleado", "agente": "agente", "supervisor": "supervisor"}


def post(url: str, body: dict, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gateway", default="http://localhost:8080")
    parser.add_argument("--dominio", default="tsupp.mx")
    parser.add_argument("--password", required=True, help="Contraseña de las cuentas de demostración")
    parser.add_argument("--limite", type=int, default=0, help="Evaluar solo las primeras N preguntas")
    args = parser.parse_args()

    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    questions = dataset["preguntas"][: args.limite or None]
    tokens = {
        role: post(f"{args.gateway}/api/v1/auth/login",
                   {"email": f"{user}@{args.dominio}", "password": args.password})["access_token"]
        for role, user in ACCOUNTS.items()
    }

    rows = []
    for i, q in enumerate(questions, 1):
        started = time.perf_counter()
        try:
            answer = post(f"{args.gateway}/api/v1/ia/sugerir", {"pregunta": q["pregunta"][:500]}, tokens[q["rol"]])
            error = None
        except urllib.error.HTTPError as exc:
            answer, error = {}, f"HTTP {exc.code}"
        latency = time.perf_counter() - started
        answered = answer.get("estado") == "respuesta_generada"
        cited = sorted({f["document_id"] for f in answer.get("fuentes", [])})
        rows.append({
            "id": q["id"], "rol": q["rol"], "tipo": q["tipo"], "debe_responder": q["debe_responder"],
            "respondio": answered, "citadas": cited, "relevantes": q["articulos_relevantes"],
            "cita_correcta": answered and bool(set(cited) & set(q["articulos_relevantes"])),
            "latencia_s": round(latency, 2), "error": error,
        })
        print(f"[{i}/{len(questions)}] {q['id']} {'✓' if answered else '·'} {cited} {latency:.1f}s")

    should = [r for r in rows if r["debe_responder"]]
    should_not = [r for r in rows if not r["debe_responder"]]
    answered = [r for r in rows if r["respondio"]]
    pct = lambda part, whole: round(100 * len(part) / len(whole), 1) if whole else None
    summary = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "dataset_version": dataset["version"],
        "preguntas": len(rows),
        "cobertura_pct": pct([r for r in should if r["respondio"]], should),
        "abstencion_correcta_pct": pct([r for r in should_not if not r["respondio"]], should_not),
        "acierto_cita_pct": pct([r for r in answered if r["cita_correcta"]], answered),
        "latencia_media_s": round(statistics.mean(r["latencia_s"] for r in rows), 2) if rows else None,
        "errores": sum(1 for r in rows if r["error"]),
    }
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (OUT / f"{stamp}.json").write_text(json.dumps({"resumen": summary, "detalle": rows}, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    (OUT / f"{stamp}.md").write_text(
        "# Resultado de evaluación RAG\n\n" + "\n".join(f"- **{k}**: {v}" for k, v in summary.items()) + "\n",
        encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
