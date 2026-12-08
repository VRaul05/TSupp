"""Ollama de prueba: implementa /api/tags, /api/embed y /api/chat."""
import hashlib
import json
import math
import re
from http.server import BaseHTTPRequestHandler


def embed(text: str) -> list[float]:
    vector = [0.0] * 1024
    for word in re.findall(r"\w+", text.lower()):
        vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 1024] += 1.0
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send({"models": [{"name": "bge-m3:latest"}, {"name": "qwen3:4b-instruct"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed":
            items = body["input"] if isinstance(body["input"], list) else [body["input"]]
            return self._send({"model": body["model"], "embeddings": [embed(t) for t in items]})
        if self.path == "/api/chat":
            context = body["messages"][-1]["content"]
            refs = sorted(set(re.findall(r"\[(S\d)\]", context)))[:2] or ["S1"]
            answer = {"resumen": "Falla de equipo de cómputo.", "sugerencias": [
                {"pasos": ["Reporta la falla con el formato de solicitud.", "Indica el número de inventario."],
                 "referencias": refs}]}
            return self._send({"message": {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)},
                               "done_reason": "stop", "eval_count": 40, "prompt_eval_count": 90})
        self.send_response(404)
        self.end_headers()
