# Servicio kb-ai · base de conocimiento y asistente RAG (Ollama)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini entrypoint.sh ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts
COPY knowledgebase ./knowledgebase

# Usuario sin privilegios
RUN sed -i "s/\r$//" entrypoint.sh && useradd --system --uid 10001 tsupp && chmod +x entrypoint.sh
USER tsupp

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2).status == 200 else 1)"
ENTRYPOINT ["./entrypoint.sh"]
