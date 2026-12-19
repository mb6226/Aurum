from datetime import UTC, datetime

import pytest

from aurum.agents.contracts import (
    AgentAnalysis,
    ConsensusSummary,
    EvidenceItem,
    ResearchPhase,
    ResearchTask,
    Stance,
    SupervisorDecision,
)
from aurum.agents.reporting import build_research_report, render_research_report


def sample_report_inputs():
    task = ResearchTask(
        task_id="report-dj30",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Summarize DJ30 market intelligence",
        market="DJ30",
        horizon="daily",
    )
    evidence = EvidenceItem(
        evidence_id="evidence:close",
        source="normalized_market_dataset",
        claim="Latest close is supported by the most recent candle.",
        observed_at=datetime(2026, 12, 18, 16, 0, tzinfo=UTC),
        available_at=datetime(2026, 12, 18, 16, 1, tzinfo=UTC),
        data_ref="market:DJ30",
        methodology="OHLCV close observation",
    )
    analysis = AgentAnalysis(
        task_id=task.task_id,
        agent_id="technical",
        agent_name="Technical Agent",
        phase=ResearchPhase.INTELLIGENCE,
        market="DJ30",
        stance=Stance.NEUTRAL,
        summary="Range conditions | no directional inference.",
        evidence=[evidence],
        confidence=0.6,
    )
    consensus = ConsensusSummary(
        task_id=task.task_id,
        participating_agents=["technical"],
        stance_counts={"neutral": 1},
        leading_stance=Stance.NEUTRAL,
        agreement_ratio=1.0,
        contested=False,
    )
    decision = SupervisorDecision(
        task_id=task.task_id,
        decision="research_summary_ready",
        rationale="No disagreement was recorded.",
        evidence_refs=[evidence.evidence_id],
        requires_human_review=False,
    )
    return task, analysis, consensus, decision


def test_report_contains_agent_analysis_evidence_and_deliberation() -> None:
    task, analysis, consensus, decision = sample_report_inputs()

    report = build_research_report(
        task,
        [analysis],
        consensus,
        decision,
        generated_at=datetime(2026, 12, 19, tzinfo=UTC),
    )
    markdown = render_research_report(report)

    assert report["market"] == "DJ30"
    assert report["evidence_register"][0]["source"] == "normalized_market_dataset"
    assert "## Specialist findings" in markdown
    assert "## Evidence register" in markdown
    assert "evidence:close" not in markdown  # Evidence ID is not a substitute for its source.
    assert "normalized_market_dataset" in markdown
    assert "Range conditions \\| no directional inference." in markdown
    assert "\\n" not in markdown


def test_report_preserves_human_review_escalation() -> None:
    task, analysis, consensus, decision = sample_report_inputs()
    decision = decision.model_copy(
        update={
            "decision": "escalate_for_human_review",
            "requires_human_review": True,
            "unresolved_disagreements": ["macro", "technical"],
        }
    )

    report = build_research_report(task, [analysis], consensus, decision)

    assert report["report_status"] == "requires_human_review"
    assert report["supervisor_decision"]["requires_human_review"] is True


def test_report_rejects_mismatched_analysis_task() -> None:
    task, analysis, consensus, decision = sample_report_inputs()
    invalid = analysis.model_copy(update={"task_id": "different-task"})

    with pytest.raises(ValueError, match="Every analysis"):
        build_research_report(task, [invalid], consensus, decision)


def test_report_rejects_consensus_with_missing_participant() -> None:
    task, analysis, consensus, decision = sample_report_inputs()
    invalid = consensus.model_copy(update={"participating_agents": ["technical", "news"]})

    with pytest.raises(ValueError, match="Consensus participants"):
        build_research_report(task, [analysis], invalid, decision)
