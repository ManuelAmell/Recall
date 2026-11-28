"""Traducción de errores a `{"error": {"code", "message", "details"}}` con su código HTTP."""

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from recall.domain.errors import RecallError

STATUS_BY_CODE: dict[str, int] = {
    "unauthorized": 401,
    "rate_limited": 429,
    "not_found": 404,
    "validation_error": 422,
    "revert_conflict": 409,
    "llm_unavailable": 503,
    "llm_replay_miss": 503,
    "llm_invalid_output": 502,
}


def error_response(status: int, code: str, message: str, details: object) -> JSONResponse:
    """Respuesta JSON con el formato de error común."""
    body = {"error": {"code": code, "message": message, "details": details or {}}}
    return JSONResponse(status_code=status, content=jsonable_encoder(body))


async def _recall_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RecallError):
        raise exc
    status = STATUS_BY_CODE.get(exc.code, 400)
    return error_response(status, exc.code, exc.message, exc.details)


async def _request_validation_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    errors = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg", ""), "type": err.get("type", "")}
        for err in exc.errors()
    ]
    return error_response(422, "validation_error", "Entrada inválida", {"errors": errors})


def register_error_handlers(app: FastAPI) -> None:
    """Registra los manejadores de `RecallError` y de validación de FastAPI."""
    app.add_exception_handler(RecallError, _recall_error_handler)
    app.add_exception_handler(RequestValidationError, _request_validation_handler)
