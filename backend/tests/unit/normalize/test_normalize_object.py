import pytest

from recall.pipeline.normalize import normalize_object


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("21 de mayo", "05-21"),
        ("12 de Mayo", "05-12"),
        ("1 de enero", "01-01"),
        ("15 de diciembre de 2026", "2026-12-15"),
        ("3 de septiembre del 2025", "2025-09-03"),
        ("3 de setiembre", "09-03"),
        ("  7 de julio  ", "07-07"),
        ("el 21 de mayo", "05-21"),
    ],
)
def test_spanish_dates_become_iso(raw: str, expected: str) -> None:
    assert normalize_object(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "Bogotá",
        "05-12",
        "2026-12-15",
        "32 de mayo",
        "30 de febrero",
        "21 de mayo en Cartagena",
        "mayo",
        "transferencias automáticas de hasta 5.000 USD",
    ],
)
def test_other_values_are_left_untouched(raw: str) -> None:
    assert normalize_object(raw) == raw
