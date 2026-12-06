"""Configuración del servicio tickets (variables de entorno)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "tickets"
    service_version: str = "1.0.0"
    # Direcciones: SOLO por variables de entorno (sin URLs fijas en el código).
    service_url: str

    database_url: str
    frontend_origin: str

    internal_service_token: str
    identity_url: str          # respaldo si el registro no responde
    kb_ai_url: str             # respaldo si el registro no responde
    registry_url: str = ""

    # Adjuntos: se guardan en un volumen propio del servicio.
    attachments_dir: str = "/data/attachments"
    max_files_per_item: int = 5
    max_file_mb: int = 10

    # Reglas de negocio
    auto_close_business_days: int = 5
    reopen_window_days: int = 10

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
if len(settings.internal_service_token.encode("utf-8")) < 32:
    raise RuntimeError("INTERNAL_SERVICE_TOKEN must contain at least 32 bytes of entropy")
