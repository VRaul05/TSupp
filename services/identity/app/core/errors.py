"""Formato de error uniforme para todos los servicios de TSupp.

Toda respuesta de error tiene la forma:
    {"error": {"code": "not_found", "message": "...", "service": "identity"},
     "detail": "..."}
`detail` se conserva por compatibilidad con clientes que ya lo leían.
"""
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

CODES = {
    400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
    409: "conflict", 413: "payload_too_large", 422: "validation_error",
    429: "too_many_requests", 502: "bad_gateway", 503: "service_unavailable",
}


def _body(status: int, message, service: str, extra: dict | None = None) -> dict:
    text = message if isinstance(message, str) else "Request could not be processed"
    error = {"code": CODES.get(status, "error"), "message": text, "service": service}
    if extra:
        error.update(extra)
    return {"error": error, "detail": message}


def install_error_handlers(app: FastAPI, service: str) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        return JSONResponse(_body(exc.status_code, exc.detail, service), status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
        body = _body(422, "Invalid request data", service, {"fields": fields})
        body["detail"] = fields
        return JSONResponse(body, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, __: Exception):
        return JSONResponse(_body(500, "Internal server error", service), status_code=500)
