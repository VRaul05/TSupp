"""Dependencias comunes: base de datos propia y usuario autenticado vía identity."""
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.clients import IdentityClient, KbAiClient, Principal
from app.core.database import SessionLocal


def get_db():
    with SessionLocal() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)


def identity_client(request: Request) -> IdentityClient:
    return request.app.state.identity


def kbai_client(request: Request) -> KbAiClient:
    return request.app.state.kbai


Identity = Annotated[IdentityClient, Depends(identity_client)]
KbAi = Annotated[KbAiClient, Depends(kbai_client)]


def user_token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session",
                            headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


Token = Annotated[str, Depends(user_token)]


def get_current_user(token: Token, identity: Identity) -> Principal:
    principal = identity.introspect(token)
    if principal is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session",
                            headers={"WWW-Authenticate": "Bearer"})
    return principal


CurrentUser = Annotated[Principal, Depends(get_current_user)]


def require_roles(*roles: str):
    def _guard(user: CurrentUser) -> Principal:
        if user.role not in roles:
            raise HTTPException(403, "Insufficient permissions")
        return user
    return _guard


Staff = Annotated[Principal, Depends(require_roles("support_agent", "supervisor"))]
Supervisor = Annotated[Principal, Depends(require_roles("supervisor"))]
Employee = Annotated[Principal, Depends(require_roles("employee"))]

KIND_BY_ROLE = {"employee": "empleado", "support_agent": "tecnico", "supervisor": "supervisor"}


def parse_code(code: str, prefix: str, offset: int) -> int:
    try:
        head, number = code.upper().split("-", 1)
        if head != prefix:
            raise ValueError
        value = int(number) - offset
        if value < 1:
            raise ValueError
        return value
    except ValueError:
        raise HTTPException(404, "Not found") from None
