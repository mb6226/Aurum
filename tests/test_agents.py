from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from aurum.agents.catalog import AGENT_CATALOG
from aurum.agents.contracts import (
    AgentAnalysis,
    EvidenceItem,
    PeerReview,
    ResearchPhase,
    ReviewVerdict,
    Stance,
)
from aurum.agents.deliberation import summarize_consensus


def analysis(agent_id: str, stance: Stance) -> AgentAnalysis:
    return AgentAnalysis(
        task_id="task-1",
        agent_id=agent_id,
        agent_name=agent_id.title(),
        phase=ResearchPhase.INTELLIGENCE,
        market="XAUUSD",
        stance=stance,
        summary="Test analysis",
        confidence=0.7,
    )


def test_catalog_contains_all_phase_roles() -> None:
    assert len(AGENT_CATALOG) >= 25
    assert {role.phase for role in AGENT_CATALOG} == {
        "phase_a",
        "phase_b",
        "phase_c",
    }


def test_consensus_summary_preserves_dissent() -> None:
    result = summarize_consensus(
        [
            analysis("technical", Stance.BULLISH),
            analysis("macro", Stance.BEARISH),
            analysis("sentiment", Stance.BULLISH),
        ]
    )
    assert result.leading_stance == Stance.BULLISH
    assert result.agreement_ratio == pytest.approx(2 / 3)
    assert result.contested is True
    assert result.dissenting_agents == ["macro"]


def test_blocking_peer_review_marks_result_contested() -> None:
    review = PeerReview(
        task_id="task-1",
        reviewer_agent_id="risk_manager",
        target_agent_id="technical",
        verdict=ReviewVerdict.BLOCK,
        rationale="Missing point-in-time evidence",
        concerns=["Potential look-ahead bias"],
    )
    result = summarize_consensus(
        [analysis("technical", Stance.BULLISH)],
        [review],
    )
    assert result.contested is True
    assert result.blocking_reviews


def test_agent_cannot_review_itself() -> None:
    with pytest.raises(ValidationError):
        PeerReview(
            task_id="task-1",
            reviewer_agent_id="technical",
            target_agent_id="technical",
            verdict=ReviewVerdict.CHALLENGE,
            rationale="Self-review is not independent",
        )


def test_evidence_availability_cannot_precede_observation() -> None:
    with pytest.raises(ValidationError):
        EvidenceItem(
            evidence_id="e1",
            source="provider",
            claim="Example claim",
            observed_at=datetime(2026, 1, 2, tzinfo=UTC),
            available_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_consensus_rejects_mixed_tasks() -> None:
    second = analysis("macro", Stance.BEARISH).model_copy(
        update={"task_id": "task-2"}
    )
    with pytest.raises(ValueError):
        summarize_consensus([analysis("technical", Stance.BULLISH), second])
