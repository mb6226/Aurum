from datetime import UTC, datetime

from aurum.agents.audit_store import AuditStore
from aurum.agents.contracts import (
    AgentAnalysis,
    DebateRound,
    PeerReview,
    ResearchPhase,
    ResearchTask,
    ReviewVerdict,
    Stance,
    SupervisorDecision,
)


def test_audit_store_persists_collaboration_artifacts(tmp_path) -> None:
    store = AuditStore(tmp_path / "audit" / "aurum.sqlite")
    task = ResearchTask(
        task_id="task-1",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Review XAUUSD conditions",
        market="XAUUSD",
    )
    analysis = AgentAnalysis(
        task_id="task-1",
        agent_id="technical",
        agent_name="Technical Agent",
        phase=ResearchPhase.INTELLIGENCE,
        market="XAUUSD",
        stance=Stance.BULLISH,
        summary="Momentum is positive",
        confidence=0.72,
    )
    review = PeerReview(
        task_id="task-1",
        reviewer_agent_id="macro",
        target_agent_id="technical",
        verdict=ReviewVerdict.CHALLENGE,
        rationale="Macro evidence is mixed",
        concerns=["Rates remain restrictive"],
    )
    debate = DebateRound(
        task_id="task-1",
        round_number=1,
        analyses=[analysis],
        reviews=[review],
    )
    decision = SupervisorDecision(
        task_id="task-1",
        decision="continue_research",
        rationale="Resolve the macro disagreement",
        unresolved_disagreements=["Macro outlook"],
        requires_human_review=True,
    )

    store.save_task(task)
    store.save_analysis(analysis)
    store.save_review(review)
    store.save_debate_round(debate)
    store.save_supervisor_decision(decision)

    # Re-open the database to verify durability across store instances.
    records = AuditStore(tmp_path / "audit" / "aurum.sqlite").list_artifacts("task-1")
    assert records["task"][0]["market"] == "XAUUSD"
    assert records["analyses"][0]["agent_id"] == "technical"
    assert records["reviews"][0]["reviewer_agent_id"] == "macro"
    assert records["debate_rounds"][0]["round_number"] == 1
    assert records["supervisor_decisions"][0]["requires_human_review"] is True
