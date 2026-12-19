"""Tests for the asynchronous multi-agent research runtime."""

import asyncio
from datetime import UTC, datetime

from aurum.agents.audit_store import AuditStore
from aurum.agents.contracts import (
    AgentAnalysis,
    EvidenceItem,
    PeerReview,
    Rebuttal,
    ResearchPhase,
    ResearchTask,
    ReviewVerdict,
    Stance,
)
from aurum.agents.runtime import ResearchRuntime


class FakeAgent:
    def __init__(self, agent_id: str, stance: Stance) -> None:
        self.agent_id = agent_id
        self.stance = stance

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_id,
            phase=task.phase,
            market=task.market,
            stance=self.stance,
            summary=f"{self.agent_id} independent analysis",
            confidence=0.75,
            evidence=[
                EvidenceItem(
                    evidence_id=f"evidence-{self.agent_id}",
                    source="test-fixture",
                    claim="Synthetic test evidence",
                    observed_at=datetime(2026, 1, 1, tzinfo=UTC),
                    available_at=datetime(2026, 1, 1, tzinfo=UTC),
                )
            ],
        )

    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview | None:
        return PeerReview(
            task_id=task.task_id,
            reviewer_agent_id=self.agent_id,
            target_agent_id=target.agent_id,
            verdict=ReviewVerdict.CHALLENGE,
            rationale="Independent synthetic review",
        )

    async def rebut(
        self, task: ResearchTask, review: PeerReview, target: AgentAnalysis
    ) -> Rebuttal:
        return Rebuttal(
            task_id=task.task_id,
            agent_id=self.agent_id,
            review_agent_id=review.reviewer_agent_id,
            response=f"Recorded challenge to {target.agent_id}",
            unresolved_concerns=[review.rationale],
        )


def make_task() -> ResearchTask:
    return ResearchTask(
        task_id="runtime-task",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Test multi-agent collaboration",
        market="XAUUSD",
    )


def test_runtime_runs_agents_reviews_and_persists_artifacts(tmp_path) -> None:
    store = AuditStore(tmp_path / "runtime.sqlite")
    runtime = ResearchRuntime(
        [
            FakeAgent("technical", Stance.BULLISH),
            FakeAgent("macro", Stance.BEARISH),
        ],
        store,
    )

    decision = asyncio.run(runtime.run(make_task()))
    artifacts = store.list_artifacts("runtime-task")

    assert decision.requires_human_review is True
    assert decision.decision == "escalate_for_human_review"
    assert len(artifacts["analyses"]) == 2
    assert len(artifacts["reviews"]) == 2
    assert len(artifacts["debate_rounds"]) == 1
    assert len(artifacts["debate_rounds"][0]["rebuttals"]) == 2
    assert len(artifacts["supervisor_decisions"]) == 1
    assert all(
        item["reviewer_agent_id"] != item["target_agent_id"] for item in artifacts["reviews"]
    )


def test_detailed_run_builds_report_from_the_same_agent_outputs(tmp_path) -> None:
    runtime = ResearchRuntime(
        [
            FakeAgent("technical", Stance.BULLISH),
            FakeAgent("macro", Stance.BEARISH),
        ],
        AuditStore(tmp_path / "detailed.sqlite"),
    )

    result = asyncio.run(runtime.run_detailed(make_task()))

    assert len(result.analyses) == 2
    assert len(result.reviews) == 2
    assert result.report["report_status"] == "requires_human_review"
    assert result.report["market"] == "XAUUSD"
    assert "Evidence register" in result.markdown_report
    assert "technical" in result.markdown_report
    assert result.consensus.contested is True
    assert len(result.rebuttals) == 2


def test_runtime_rejects_duplicate_agent_ids(tmp_path) -> None:
    agents = [
        FakeAgent("technical", Stance.BULLISH),
        FakeAgent("technical", Stance.NEUTRAL),
    ]
    try:
        ResearchRuntime(agents, AuditStore(tmp_path / "duplicates.sqlite"))
    except ValueError as exc:
        assert "unique" in str(exc)
    else:
        raise AssertionError("Duplicate agent IDs should be rejected")
