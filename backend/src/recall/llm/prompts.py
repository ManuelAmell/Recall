"""Carga de prompts desde `recall/prompts/*.md`. Los `.md` son la fuente de verdad.

De cada archivo se usan dos secciones:
- `## System`: el texto del system prompt (hasta el siguiente `## `).
- `## User (plantilla)`: el primer bloque de código, que se rellena con `str.format`.

Las anotaciones de documentación al final de una línea de la plantilla
(`{facts_as_lines}      # [fct_A2] ...`) se eliminan antes de formatear.
"""

import html
import re
import string
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from recall.domain.errors import ValidationError

PROMPTS_DIR: Path = Path(__file__).resolve().parents[1] / "prompts"

_SECTION_RE = re.compile(r"^## (?P<title>.+?)\s*$", re.MULTILINE)
_CODE_BLOCK_RE = re.compile(r"```[^\n]*\n(?P<body>.*?)\n```", re.DOTALL)
_ANNOTATION_RE = re.compile(r"[ \t]{2,}#[ \t].*$", re.MULTILINE)


@dataclass(frozen=True)
class PromptTemplate:
    """Prompt cargado: system y plantilla de usuario con sus variables."""

    name: str
    system: str
    user_template: str
    variables: frozenset[str]

    def render_user(self, **variables: Any) -> str:
        """Rellena la plantilla de usuario. Falla si falta alguna variable.

        Todos los valores se escapan como texto XML (`<`, `>`, `&`) para que un dato
        no pueda cerrar la etiqueta que lo envuelve ni abrir otra (invariante 5).
        """
        missing = self.variables - variables.keys()
        if missing:
            raise ValidationError(
                f"Faltan variables para el prompt '{self.name}': {sorted(missing)}",
                {"prompt": self.name, "missing": sorted(missing)},
            )
        escaped = {key: escape_xml(value) for key, value in variables.items()}
        return self.user_template.format(**escaped)


def escape_xml(value: Any) -> str:
    """Escapa un valor como texto XML (sin tocar comillas, para no romper JSON)."""
    return html.escape(str(value), quote=False)


def _sections(text: str) -> dict[str, str]:
    matches = list(_SECTION_RE.finditer(text))
    sections: dict[str, str] = {}
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections[match.group("title").strip()] = text[match.end() : end].strip()
    return sections


def _template_variables(template: str) -> frozenset[str]:
    return frozenset(
        field for _, field, _, _ in string.Formatter().parse(template) if field is not None
    )


def parse_prompt(name: str, text: str) -> PromptTemplate:
    """Separa un prompt `.md` en system y plantilla de usuario."""
    sections = _sections(text)
    system = sections.get("System")
    user_section = next((v for k, v in sections.items() if k.startswith("User")), None)
    if not system or user_section is None:
        raise ValidationError(
            f"El prompt '{name}' no tiene secciones '## System' y '## User (plantilla)'",
            {"prompt": name},
        )
    block = _CODE_BLOCK_RE.search(user_section)
    if block is None:
        raise ValidationError(
            f"La sección User del prompt '{name}' no tiene bloque de código", {"prompt": name}
        )
    template = _ANNOTATION_RE.sub("", block.group("body"))
    return PromptTemplate(
        name=name,
        system=system,
        user_template=template,
        variables=_template_variables(template),
    )


@lru_cache(maxsize=32)
def load_prompt(name: str) -> PromptTemplate:
    """Carga `prompts/<name>.md` (cacheado)."""
    path = PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        raise ValidationError(f"No existe el prompt '{name}' en {PROMPTS_DIR}", {"prompt": name})
    return parse_prompt(name, path.read_text(encoding="utf-8"))


def render_user(name: str, **variables: Any) -> str:
    """Atajo: carga el prompt `name` y rellena su plantilla de usuario."""
    return load_prompt(name).render_user(**variables)
