"""Configuración del servicio identity (variables de entorno)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "identity"
    service_version: str = "1.0.0"
    # Direcciones: SOLO por variables de entorno (criterio de descubrimiento, sin URLs fijas).
    # URL con la que los demás servicios alcanzan a este (se publica en el registro).
    service_url: str

    database_url: str
    frontend_origin: str

    # Un secreto único por despliegue. NUNCA se sube al repositorio.
    jwt_secret: str
    jwt_issuer: str = "tsupp"
    institutional_email_domain: str
    password_reset_base_url: str

    # Secreto compartido SOLO entre servicios internos (cabecera X-Service-Token).
    internal_service_token: str

    # Registro de servicios (vacío = no registrarse; útil en pruebas).
    registry_url: str = ""

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_starttls: bool = True

    # Arranque: primer supervisor y cuentas de demostración.
    bootstrap_supervisor_name: str = ""
    bootstrap_supervisor_email: str = ""
    bootstrap_supervisor_password: str = ""
    seed_demo_users: bool = False
    demo_users_password: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
if len(settings.jwt_secret.encode("utf-8")) < 32:
    raise RuntimeError("JWT_SECRET must contain at least 32 bytes of entropy")
if len(settings.internal_service_token.encode("utf-8")) < 32:
    raise RuntimeError("INTERNAL_SERVICE_TOKEN must contain at least 32 bytes of entropy")
if not settings.institutional_email_domain.strip():
    raise RuntimeError("INSTITUTIONAL_EMAIL_DOMAIN is required")
