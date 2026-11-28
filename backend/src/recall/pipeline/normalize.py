"""Normalización determinista del objeto de un hecho extraído.

El vocabulario pide las fechas en ISO (`deadline_is` → `2026-12-15`, `birthday_is` →
`05-12`), pero el extractor a veces las escribe en español ("21 de mayo"). Sin
normalizar, "21 de mayo" y "05-21" no se reconocen como el mismo valor (duplicados y
conflictos fallan) y el estado no coincide con lo que espera el resto del sistema.

Solo se toca un objeto que es ENTERO una fecha en español; cualquier otro valor se
devuelve tal cual.
"""

import re
import unicodedata
from datetime import date

_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
_SPANISH_DATE = re.compile(
    r"(?:el\s+)?(?P<day>\d{1,2})\s+de\s+(?P<month>[a-z]+)(?:\s+del?\s+(?P<year>\d{4}))?"
)
_LEAP_YEAR = 2000
"""Año bisiesto para validar un día y mes sin año (el 29 de febrero existe)."""


def normalize_object(value: str) -> str:
    """ "21 de mayo" → `05-21`; "15 de diciembre de 2026" → `2026-12-15`. Lo demás, igual."""
    match = _SPANISH_DATE.fullmatch(_fold(value))
    if match is None:
        return value
    month = _MONTHS.get(match["month"])
    if month is None:
        return value
    day = int(match["day"])
    year = int(match["year"]) if match["year"] else None
    try:
        date(year or _LEAP_YEAR, month, day)
    except ValueError:
        return value
    return f"{year:04d}-{month:02d}-{day:02d}" if year else f"{month:02d}-{day:02d}"


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.strip().casefold())
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())
