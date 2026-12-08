"""Arranque idempotente del servicio identity (lo ejecuta el contenedor al iniciar).

1. Si BOOTSTRAP_SUPERVISOR_EMAIL/PASSWORD están definidos y no existe ningún
   supervisor activo, crea el primer supervisor.
2. Si SEED_DEMO_USERS=true, crea (una sola vez) un agente y un empleado de
   demostración con DEMO_USERS_PASSWORD. Nunca sobrescribe cuentas existentes.
"""
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import assert_institutional_email, hash_password
from app.models.user import User


def ensure_user(db, *, name: str, email: str, password: str, role: str) -> None:
    email = assert_institutional_email(email)
    if db.scalar(select(User.id).where(User.email == email)):
        print(f"  = {email} ya existe")
        return
    db.add(User(name=name, email=email, password_hash=hash_password(password), role=role))
    print(f"  + {email} ({role}) creado")


def main() -> None:
    with SessionLocal.begin() as db:
        if settings.bootstrap_supervisor_email and settings.bootstrap_supervisor_password:
            has_supervisor = db.scalar(select(User.id).where(User.role == "supervisor", User.is_active.is_(True)))
            if has_supervisor is None:
                ensure_user(db, name=settings.bootstrap_supervisor_name or "Supervisor",
                            email=settings.bootstrap_supervisor_email,
                            password=settings.bootstrap_supervisor_password, role="supervisor")
        if settings.seed_demo_users:
            if not settings.demo_users_password:
                raise SystemExit("SEED_DEMO_USERS=true requiere DEMO_USERS_PASSWORD")
            domain = settings.institutional_email_domain.strip().lstrip("@")
            ensure_user(db, name="Ana Agente", email=f"agente@{domain}",
                        password=settings.demo_users_password, role="support_agent")
            ensure_user(db, name="Luis Técnico", email=f"tecnico@{domain}",
                        password=settings.demo_users_password, role="support_agent")
            ensure_user(db, name="Raúl Empleado", email=f"empleado@{domain}",
                        password=settings.demo_users_password, role="employee")
    print("identity: arranque completado")


if __name__ == "__main__":
    main()
