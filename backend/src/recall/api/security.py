"""Autenticación de admin y límite de peticiones para exponer la API a internet.

Sin `RECALL_ADMIN_TOKEN` (uso local) todo sigue abierto. Con token, solo las operaciones
de humano exigen `Authorization: Bearer <token>`; el modo jurado (lecturas, `POST /episodes`
y `POST /recall`) queda público. El límite es una ventana fija en memoria por IP, sin
dependencias nuevas y sin estado compartido entre procesos.
"""

import hmac
import threading
import time
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from recall.api.settings import ApiSettings
from recall.domain.errors import RecallError

WINDOW_SECONDS = 60
MAX_TRACKED_CLIENTS = 4096


class UnauthorizedError(RecallError):
    """Falta el token de admin o no coincide (401)."""

    code = "unauthorized"


class RateLimitedError(RecallError):
    """Se superó `RECALL_RATE_LIMIT_PER_MIN` (429)."""

    code = "rate_limited"


@dataclass
class _Window:
    start: int
    count: int


class RateLimiter:
    """Ventana fija en memoria: `limit` peticiones por clave y minuto; `limit <= 0` no limita."""

    def __init__(self, limit_per_minute: int) -> None:
        self.limit_per_minute = limit_per_minute
        self._lock = threading.Lock()
        self._windows: dict[str, _Window] = {}

    def allow(self, key: str, now: float | None = None) -> bool:
        """¿Se permite otra petición de `key` en la ventana actual?"""
        if self.limit_per_minute <= 0:
            return True
        start = int((time.monotonic() if now is None else now) // WINDOW_SECONDS)
        with self._lock:
            current = self._windows.get(key)
            if current is None or current.start != start:
                self._prune(start)
                self._windows[key] = _Window(start=start, count=1)
                return True
            current.count += 1
            return current.count <= self.limit_per_minute

    def _prune(self, start: int) -> None:
        """Con muchas IPs, tira las ventanas viejas para que el diccionario no crezca."""
        if len(self._windows) < MAX_TRACKED_CLIENTS:
            return
        self._windows = {
            key: window for key, window in self._windows.items() if window.start == start
        }


def settings_of(request: Request) -> ApiSettings:
    """Ajustes de la app (los fija `create_app`)."""
    settings: ApiSettings = request.app.state.api_settings
    return settings


def client_ip(request: Request, *, trust_proxy: bool) -> str:
    """IP del cliente; con `RECALL_TRUST_PROXY=1` manda la primera de `X-Forwarded-For`."""
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client is not None else "unknown"


def _bearer_token(header: str | None) -> str | None:
    """Extrae el token de `Authorization: Bearer <token>`; None si falta o está mal formada."""
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def require_admin(request: Request) -> None:
    """Exige `Authorization: Bearer <RECALL_ADMIN_TOKEN>` si el token está configurado."""
    expected = settings_of(request).admin_token
    if expected is None:
        return
    provided = _bearer_token(request.headers.get("authorization"))
    if provided is None or not hmac.compare_digest(provided.encode(), expected.encode()):
        raise UnauthorizedError(
            "esta operación exige el token de administrador",
            {"header": "Authorization: Bearer <RECALL_ADMIN_TOKEN>"},
        )


def rate_limit(request: Request) -> None:
    """Aplica el límite por IP a las rutas que gastan LLM (si el límite está activo)."""
    limiter: RateLimiter = request.app.state.rate_limiter
    if limiter.limit_per_minute <= 0:
        return
    settings = settings_of(request)
    if not limiter.allow(client_ip(request, trust_proxy=settings.trust_proxy)):
        raise RateLimitedError(
            "demasiadas peticiones; espera un minuto",
            {"limit_per_min": limiter.limit_per_minute},
        )


AdminDep = Annotated[None, Depends(require_admin)]
"""Dependencia de las operaciones de humano: exige el token si está configurado."""

RateLimitDep = Annotated[None, Depends(rate_limit)]
"""Dependencia de las rutas que gastan LLM: aplica el límite por IP."""
