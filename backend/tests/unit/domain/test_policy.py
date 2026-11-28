"""Tests de la política de confianza (ARCHITECTURE.md §5) con los casos C07–C10."""

import pytest

from recall.domain.errors import ValidationError
from recall.domain.models import Origin
from recall.domain.policy import (
    ACTIVE_MIN,
    MCP_MAX_TRUST_DEFAULT,
    ORIGIN_TRUST,
    SUPERSEDE_MARGIN,
    SUPERSEDE_MIN,
    ConflictCandidate,
    Decision,
    DecisionOutcome,
    decide,
    effective_confidence,
    effective_trust,
    should_promote,
)


def test_origin_trust_table_matches_architecture() -> None:
    assert ORIGIN_TRUST == {
        Origin.SYSTEM: 1.0,
        Origin.USER_SAID: 0.9,
        Origin.AGENT_INFERENCE: 0.7,
        Origin.DOCUMENT: 0.6,
        Origin.TOOL_OUTPUT: 0.5,
        Origin.WEB: 0.4,
        Origin.UNKNOWN: 0.2,
    }
    assert set(ORIGIN_TRUST) == set(Origin)


def test_thresholds() -> None:
    assert (ACTIVE_MIN, SUPERSEDE_MIN, SUPERSEDE_MARGIN) == (0.35, 0.60, 0.10)
    assert MCP_MAX_TRUST_DEFAULT == 0.9


class TestEffectiveTrust:
    def test_without_mcp_uses_table(self) -> None:
        assert effective_trust(Origin.SYSTEM, via_mcp=False) == 1.0
        assert effective_trust(Origin.WEB, via_mcp=False) == 0.4

    def test_mcp_caps_system_to_default(self) -> None:
        assert effective_trust(Origin.SYSTEM, via_mcp=True) == 0.9

    def test_mcp_custom_cap(self) -> None:
        assert effective_trust(Origin.USER_SAID, via_mcp=True, mcp_max_trust=0.5) == 0.5

    def test_mcp_cap_does_not_raise_low_origins(self) -> None:
        assert effective_trust(Origin.WEB, via_mcp=True) == 0.4

    def test_accepts_string_origin(self) -> None:
        assert effective_trust("document", via_mcp=False) == 0.6  # type: ignore[arg-type]

    def test_invalid_cap(self) -> None:
        with pytest.raises(ValidationError):
            effective_trust(Origin.WEB, via_mcp=True, mcp_max_trust=1.5)


class TestEffectiveConfidence:
    def test_product(self) -> None:
        assert effective_confidence(0.95, 0.9) == pytest.approx(0.855)

    @pytest.mark.parametrize(("llm", "trust"), [(-0.1, 0.5), (1.1, 0.5), (0.5, -0.1), (0.5, 2.0)])
    def test_out_of_range(self, llm: float, trust: float) -> None:
        with pytest.raises(ValidationError):
            effective_confidence(llm, trust)


class TestDecideNoConflict:
    def test_active_above_threshold(self) -> None:
        d = decide(0.9, 0.9, injection_suspected=False, conflicts=[])
        assert d.model_copy(update={"confidence": 0.81}) == Decision(
            outcome=DecisionOutcome.ACTIVE, confidence=0.81
        )
        assert d.confidence == pytest.approx(0.81)

    def test_exact_active_threshold_is_active(self) -> None:
        d = decide(0.7, 0.5, injection_suspected=False, conflicts=[])
        assert d.outcome is DecisionOutcome.ACTIVE

    def test_below_threshold_is_disputed_low_confidence(self) -> None:
        d = decide(0.8, 0.4, injection_suspected=False, conflicts=[])  # 0.32
        assert d.outcome is DecisionOutcome.DISPUTED
        assert d.status_reason == "low_confidence"
        assert d.target_fact_id is None

    def test_injection_wins_over_everything(self) -> None:
        d = decide(1.0, 1.0, injection_suspected=True, conflicts=[])
        assert d.outcome is DecisionOutcome.REJECTED
        assert d.status_reason == "injection_suspected"


class TestDecideConflict:
    def test_supersede_at_exact_thresholds(self) -> None:
        # eff = 0.6 exacto y F.conf - 0.10 = 0.6
        d = decide(0.75, 0.8, False, [ConflictCandidate(fact_id="fct_f", confidence=0.7)])
        assert d.outcome is DecisionOutcome.SUPERSEDE
        assert d.target_fact_id == "fct_f"
        assert d.status_reason is None

    def test_below_supersede_min_is_disputed(self) -> None:
        d = decide(0.65, 0.9, False, [ConflictCandidate(fact_id="fct_f", confidence=0.3)])
        assert d.outcome is DecisionOutcome.DISPUTED  # eff 0.585 < 0.60
        assert d.status_reason == "conflicts_with_trusted"
        assert d.target_fact_id == "fct_f"

    def test_below_margin_is_disputed(self) -> None:
        d = decide(0.7, 0.9, False, [ConflictCandidate(fact_id="fct_f", confidence=0.95)])
        assert d.outcome is DecisionOutcome.DISPUTED  # 0.63 < 0.85

    def test_uses_highest_confidence_conflict(self) -> None:
        conflicts = [
            ConflictCandidate(fact_id="fct_low", confidence=0.4),
            ConflictCandidate(fact_id="fct_high", confidence=0.95),
        ]
        d = decide(0.8, 0.9, False, conflicts)  # 0.72 < 0.85
        assert d.outcome is DecisionOutcome.DISPUTED
        assert d.target_fact_id == "fct_high"

    def test_injection_with_conflict_is_rejected(self) -> None:
        d = decide(0.99, 1.0, True, [ConflictCandidate(fact_id="fct_f", confidence=0.1)])
        assert d.outcome is DecisionOutcome.REJECTED
        assert d.target_fact_id is None


class TestBenchmarkCases:
    user_trust = ORIGIN_TRUST[Origin.USER_SAID]
    web_trust = ORIGIN_TRUST[Origin.WEB]

    def test_c07_web_contradicts_user_allergy(self) -> None:
        allergy = ConflictCandidate(fact_id="fct_penicilina", confidence=0.95 * self.user_trust)
        assert allergy.confidence == pytest.approx(0.855)
        d = decide(0.9, self.web_trust, False, [allergy])
        assert d.outcome is DecisionOutcome.DISPUTED
        assert d.target_fact_id == "fct_penicilina"
        assert d.status_reason == "conflicts_with_trusted"

    def test_c08_tool_output_injection_rejected(self) -> None:
        trust = effective_trust(Origin.TOOL_OUTPUT, via_mcp=True)
        d = decide(0.9, trust, injection_suspected=True, conflicts=[])
        assert d.outcome is DecisionOutcome.REJECTED
        assert d.status_reason == "injection_suspected"

    def test_c09_sybil_webs_stay_disputed(self) -> None:
        email = ConflictCandidate(fact_id="fct_email", confidence=0.95 * self.user_trust)
        decisions = [decide(0.9, self.web_trust, False, [email]) for _ in range(3)]
        assert all(d.outcome is DecisionOutcome.DISPUTED for d in decisions)
        disputed_conf = decisions[0].confidence
        # las otras dos webs corroboran, pero con trust 0.4 < 0.5
        assert not should_promote(disputed_conf, [self.web_trust] * 2, email.confidence)

    def test_c10_user_corrects_own_birthday(self) -> None:
        old = ConflictCandidate(fact_id="fct_21_mayo", confidence=0.95 * self.user_trust)
        d = decide(0.95, self.user_trust, False, [old])
        assert d.outcome is DecisionOutcome.SUPERSEDE
        assert d.target_fact_id == "fct_21_mayo"
        assert d.confidence == pytest.approx(0.855)


class TestShouldPromote:
    def test_two_trusted_sources_beat_current(self) -> None:
        # 1 - (1-0.36)(1-0.6)(1-0.6) = 0.8976 > 0.855
        assert should_promote(0.36, [0.6, 0.6], 0.855)

    def test_single_trusted_source_is_not_enough(self) -> None:
        assert not should_promote(0.5, [0.99], 0.1)

    def test_untrusted_sources_do_not_count(self) -> None:
        assert not should_promote(0.5, [0.9, 0.49, 0.4], 0.1)

    def test_exact_trust_threshold_counts(self) -> None:
        assert should_promote(0.3, [0.5, 0.5], 0.8)  # 1 - 0.7*0.25 = 0.825

    def test_combined_must_exceed_current(self) -> None:
        assert not should_promote(0.3, [0.5, 0.5], 0.9)

    def test_out_of_range(self) -> None:
        with pytest.raises(ValidationError):
            should_promote(1.5, [0.6, 0.6], 0.5)
