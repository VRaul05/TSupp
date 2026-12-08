import csv
import io
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.auth import audit
from app.api.deps import Db, require_roles
from app.core.security import assert_institutional_email, hash_password
from app.models.auth import AuditEvent
from app.models.user import User
from app.schemas.auth import CreateUserRequest, UpdateUserRequest, UserResponse

router = APIRouter(prefix="/api/v1/admin/users", tags=["Administración de usuarios"])
Supervisor = Annotated[User, Depends(require_roles("supervisor"))]


@router.post("", response_model=UserResponse, status_code=201)
def create_user(payload: CreateUserRequest, db: Db, supervisor: Supervisor):
    try:
        email = assert_institutional_email(str(payload.email))
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    user = User(name=payload.name.strip(), email=email, password_hash=password_hash,
                role=payload.role, is_active=True)
    db.add(user)
    try:
        db.flush()
        audit(db, actor=supervisor, action="admin.user_created", target=str(user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Account already exists") from None
    db.refresh(user)
    return user


@router.get("", response_model=list[UserResponse])
def list_users(db: Db, supervisor: Supervisor):
    return db.scalars(select(User).order_by(User.name)).all()


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(user_id: UUID, payload: UpdateUserRequest, db: Db, supervisor: Supervisor):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Account not found")
    if payload.name is None and payload.role is None and payload.is_active is None:
        raise HTTPException(422, "No changes provided")
    # A supervisor must not accidentally remove their own access.
    if user.id == supervisor.id and (payload.is_active is False or (payload.role and payload.role != "supervisor")):
        raise HTTPException(409, "You cannot remove your own supervisor access")
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    audit(db, actor=supervisor, action="admin.user_updated", target=str(user.id))
    db.commit()
    db.refresh(user)
    return user


# ---------------- Alta masiva por CSV ----------------

ROLE_ALIASES = {
    "empleado": "employee", "employee": "employee",
    "agente": "support_agent", "agente de soporte": "support_agent", "support_agent": "support_agent",
    "tecnico": "support_agent", "técnico": "support_agent",
    "supervisor": "supervisor",
}
HEADER_ALIASES = {
    "nombre": "name", "name": "name",
    "correo": "email", "email": "email", "correo institucional": "email",
    "rol": "role", "role": "role",
    "contraseña": "password", "contrasena": "password", "password": "password",
}
MAX_IMPORT_ROWS = 1000


class ImportRequest(BaseModel):
    csv: str = Field(min_length=10, max_length=500_000,
                     description="Contenido del CSV: nombre,correo,rol[,contraseña]. Separador coma o punto y coma.")
    dry_run: bool = Field(default=False, description="Solo validar, sin crear cuentas.")


class ImportRow(BaseModel):
    line: int
    email: str
    name: str = ""
    role: str = ""
    status: Literal["creado", "valido", "existe", "error"]
    message: str = ""
    temporary_password: str | None = None


class ImportResult(BaseModel):
    dry_run: bool
    created: int
    valid: int
    existing: int
    errors: int
    rows: list[ImportRow]


def temporary_password() -> str:
    # 16 caracteres aleatorios + sufijo que cumple cualquier política de complejidad.
    return secrets.token_urlsafe(12) + "-Ts1"


def _parse_csv(text: str) -> list[dict]:
    text = text.lstrip("\ufeff")
    first = text.splitlines()[0] if text.strip() else ""
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader]
    if not rows:
        raise HTTPException(422, "The CSV file is empty")
    header = [HEADER_ALIASES.get(h.strip().lower(), h.strip().lower()) for h in rows[0]]
    if not {"name", "email", "role"} <= set(header):
        raise HTTPException(422, "The CSV header must include nombre, correo and rol")
    body = rows[1:]
    if len(body) > MAX_IMPORT_ROWS:
        raise HTTPException(422, f"At most {MAX_IMPORT_ROWS} rows per file")
    out = []
    for i, r in enumerate(body, start=2):
        if not any(c.strip() for c in r):
            continue
        out.append({"line": i, **{header[j]: (r[j].strip() if j < len(r) else "") for j in range(len(header))}})
    return out


@router.post("/importar", response_model=ImportResult)
def import_users(payload: ImportRequest, db: Db, supervisor: Supervisor):
    """Crea cuentas a partir de un CSV. Las contraseñas temporales se muestran UNA sola vez."""
    parsed = _parse_csv(payload.csv)
    existing = {e for e in db.scalars(select(User.email)).all()}
    seen: set[str] = set()
    result: list[ImportRow] = []
    for row in parsed:
        raw_email = row.get("email", "")
        item = ImportRow(line=row["line"], email=raw_email, name=row.get("name", ""), status="error")
        role = ROLE_ALIASES.get(row.get("role", "").strip().lower())
        try:
            email = assert_institutional_email(raw_email)
        except ValueError as exc:
            item.message = str(exc); result.append(item); continue
        item.email = email
        if len(item.name) < 2:
            item.message = "Name is required"; result.append(item); continue
        if role is None:
            item.message = "Role must be empleado, agente or supervisor"; result.append(item); continue
        item.role = role
        if email in existing or email in seen:
            item.status, item.message = "existe", "Account already exists"; result.append(item); continue
        password = row.get("password") or ""
        generated = not password
        if generated:
            password = temporary_password()
        elif len(password) < 12:
            item.message = "Password must have at least 12 characters"; result.append(item); continue
        seen.add(email)
        if payload.dry_run:
            item.status = "valido"; result.append(item); continue
        db.add(User(name=item.name, email=email, password_hash=hash_password(password), role=role, is_active=True))
        item.status = "creado"
        item.temporary_password = password if generated else None
        result.append(item)
    if not payload.dry_run:
        created = sum(1 for r in result if r.status == "creado")
        if created:
            audit(db, actor=supervisor, action="admin.users_imported", target=f"{created} cuentas")
        db.commit()
    return ImportResult(
        dry_run=payload.dry_run,
        created=sum(1 for r in result if r.status == "creado"),
        valid=sum(1 for r in result if r.status == "valido"),
        existing=sum(1 for r in result if r.status == "existe"),
        errors=sum(1 for r in result if r.status == "error"),
        rows=result,
    )


class TemporaryPassword(BaseModel):
    temporary_password: str


@router.post("/{user_id}/contrasena-temporal", response_model=TemporaryPassword)
def reset_to_temporary_password(user_id: UUID, db: Db, supervisor: Supervisor):
    """El supervisor genera una contraseña temporal (se muestra una sola vez)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Account not found")
    password = temporary_password()
    user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.first_failed_at = None
    user.locked_until = None
    audit(db, actor=supervisor, action="admin.password_reset", target=str(user.id))
    db.commit()
    return TemporaryPassword(temporary_password=password)


# ---------------- Estadísticas para el dashboard ----------------

class IdentityStats(BaseModel):
    total_users: int
    active_users: int
    by_role: dict[str, int]
    logins_last_7_days: int
    failed_logins_last_7_days: int
    logins_by_day: list[dict]


@router.get("/estadisticas", response_model=IdentityStats)
def identity_stats(db: Db, supervisor: Supervisor):
    by_role = {role: n for role, n in db.execute(select(User.role, func.count()).group_by(User.role)).all()}
    since = datetime.now(timezone.utc) - timedelta(days=7)
    stamps = db.scalars(select(AuditEvent.timestamp).where(AuditEvent.action == "auth.login_success",
                                                            AuditEvent.timestamp >= since)).all()
    per_day: dict[str, int] = {}
    for ts in stamps:
        per_day[ts.date().isoformat()] = per_day.get(ts.date().isoformat(), 0) + 1
    return IdentityStats(
        total_users=sum(by_role.values()),
        active_users=db.scalar(select(func.count()).select_from(User).where(User.is_active.is_(True))) or 0,
        by_role={r: by_role.get(r, 0) for r in ("employee", "support_agent", "supervisor")},
        logins_last_7_days=len(stamps),
        failed_logins_last_7_days=db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "auth.login_failed", AuditEvent.timestamp >= since)) or 0,
        logins_by_day=[{"day": d, "count": per_day[d]} for d in sorted(per_day)],
    )
