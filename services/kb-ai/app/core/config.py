"""Configuración del servicio kb-ai (variables de entorno)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "kb-ai"
    service_version: str = "1.0.0"
    # Direcciones: SOLO por variables de entorno (sin URLs fijas en el código).
    service_url: str

    database_url: str
    frontend_origin: str

    # Comunicación con otros servicios
    internal_service_token: str
    identity_url: str          # respaldo si el registro no responde
    registry_url: str = ""

    # IA local (Ollama en la red interna de Docker)
    tsupp_ollama_url: str
    tsupp_ai_model: str = "qwen3:4b-instruct"
    tsupp_embed_model: str = "bge-m3"
    tsupp_ai_min_similarity: float = 0.60

    # Arranque: importar los artículos G-04 como borradores si la base está vacía.
    kb_auto_import: bool = True

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
if len(settings.internal_service_token.encode("utf-8")) < 32:
    raise RuntimeError("INTERNAL_SERVICE_TOKEN must contain at least 32 bytes of entropy")
