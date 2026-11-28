"""Carga y render de los 4 prompts."""

import pytest

from recall.domain.errors import ValidationError
from recall.llm.prompts import load_prompt, parse_prompt, render_user

EXPECTED_VARIABLES = {
    "extract_facts": {
        "origin",
        "source_label",
        "occurred_at",
        "predicates_with_cardinality",
        "known_entities",
        "content",
    },
    "detect_contradiction": {"new_fact_json", "existing_facts_json"},
    "answer_with_citations": {
        "now",
        "valid_at_or_null",
        "facts_as_lines",
        "disputed_as_lines",
        "question",
    },
    "sleep_cycle": {"clusters_json", "entities_json"},
}


@pytest.mark.parametrize("name", sorted(EXPECTED_VARIABLES))
def test_load_prompt_separates_system_and_template(name: str) -> None:
    prompt = load_prompt(name)
    assert prompt.system
    assert "## " not in prompt.system
    assert "JSON" in prompt.system
    assert prompt.variables == EXPECTED_VARIABLES[name]


@pytest.mark.parametrize("name", sorted(EXPECTED_VARIABLES))
def test_render_user_fills_all_variables_without_key_error(name: str) -> None:
    values = {var: f"<<{var}>>" for var in EXPECTED_VARIABLES[name]}
    rendered = render_user(name, **values)
    for value in values.values():
        assert value in rendered
    assert "{" not in rendered  # no quedan placeholders
    assert "  # " not in rendered  # anotaciones de documentación eliminadas


def test_render_user_keeps_braces_inside_values() -> None:
    rendered = render_user(
        "detect_contradiction",
        new_fact_json='{"subject": "usuario"}',
        existing_facts_json="[]",
    )
    assert '{"subject": "usuario"}' in rendered


def test_render_user_missing_variable_raises_own_error() -> None:
    with pytest.raises(ValidationError) as info:
        render_user("detect_contradiction", new_fact_json="{}")
    assert "existing_facts_json" in info.value.message


def test_unknown_prompt_raises() -> None:
    with pytest.raises(ValidationError):
        load_prompt("no_existe")


def test_parse_prompt_without_sections_raises() -> None:
    with pytest.raises(ValidationError):
        parse_prompt("roto", "# Sin secciones\n")
