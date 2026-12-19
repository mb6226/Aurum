"""Provider-independent asynchronous multi-agent research runtime."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol

from aurum.agents.audit_store import AuditStore
from aurum.agents.contracts import (
    AgentAnalysis,
    ConsensusSummary,
    DebateRound,
    PeerReview,
    ResearchTask,
    Rebuttal,
    SupervisorDecision,
)
from aurum.agents.deliberation import summarize_consensus
from aurum.agents.reporting import build_research_report, render_research_report


class ResearchAgent(Protocol):
    """Specialist interface; implementations may use rules, models, or external data."""

    agent_id: str

    async def analyze(self, task: ResearchTask) -> AgentAnalysis: ...

    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview | None: ...


class Supervisor(Protocol):
    async def decide(
        self,
        task: ResearchTask,
        analyses: list[AgentAnalysis],
        reviews: list[PeerReview],
        consensus: ConsensusSummary,
    ) -> SupervisorDecision: ...


@dataclass(frozen=True)
class ResearchRunResult:
    """Complete in-memory output of one audited research run."""

    analyses: list[AgentAnalysis]
    reviews: list[PeerReview]
    rebuttals: list[Rebuttal]
    consensus: ConsensusSummary
    decision: SupervisorDecision
    report: dict[str, Any]
    markdown_report: str


class ConservativeSupervisor:
    """Safe default that escalates disagreement instead of inventing a conclusion."""

    async def decide(
        self,
        task: ResearchTask,
        analyses: list[AgentAnalysis],
        reviews: list[PeerReview],
        consensus: ConsensusSummary,
    ) -> SupervisorDecision:
        blocking = consensus.blocking_reviews
        unresolved = list(consensus.dissenting_agents) + blocking
        needs_human = consensus.contested or bool(blocking)
        return SupervisorDecision(
            task_id=task.task_id,
            decision=("escalate_for_human_review" if needs_human else "research_summary_ready"),
            rationale=(
                "Material disagreement or an actionable peer-review objection remains."
                if needs_human
                else "Specialist analyses completed without recorded dissent or blocking review."
            ),
            unresolved_disagreements=unresolved,
            evidence_refs=sorted(
                {item.evidence_id for analysis in analyses for item in analysis.evidence}
            ),
            requires_human_review=needs_human,
            metadata={
                "analysis_count": len(analyses),
                "review_count": len(reviews),
                "consensus_is_not_truth": True,
            },
        )


class ResearchRuntime:
    """Run independent analyses, cross-review, consensus, supervision, and reporting."""

    def __init__(
        self,
        agents: list[ResearchAgent],
        audit_store: AuditStore,
        supervisor: Supervisor | None = None,
    ) -> None:
        if not agents:
            raise ValueError("At least one research agent is required")
        agent_ids = [agent.agent_id for agent in agents]
        if len(agent_ids) != len(set(agent_ids)):
            raise ValueError("Research agent IDs must be unique")
        self.agents = agents
        self.audit_store = audit_store
        self.supervisor = supervisor or ConservativeSupervisor()

    async def run(self, task: ResearchTask) -> SupervisorDecision:
        """Compatibility API returning only the Supervisor decision."""
        result = await self.run_detailed(task)
        return result.decision

    async def run_detailed(self, task: ResearchTask) -> ResearchRunResult:
        """Execute a full research cycle and produce its evidence-linked report."""
        self.audit_store.save_task(task)

        analyses = await asyncio.gather(*(agent.analyze(task) for agent in self.agents))
        for agent, analysis in zip(self.agents, analyses, strict=True):
            if analysis.task_id != task.task_id or analysis.agent_id != agent.agent_id:
                raise ValueError(
                    f"Agent {agent.agent_id!r} returned an analysis with mismatched identity"
                )

        review_jobs = [
            agent.review(task, target)
            for agent in self.agents
            for target in analyses
            if agent.agent_id != target.agent_id
        ]
        review_results = await asyncio.gather(*review_jobs) if review_jobs else []
        reviews = [review for review in review_results if review is not None]
        agent_ids = {agent.agent_id for agent in self.agents}
        for review in reviews:
            if review.reviewer_agent_id not in agent_ids or review.target_agent_id not in agent_ids:
                raise ValueError("Peer review references an unknown research agent")
            if review.task_id != task.task_id:
                raise ValueError("Peer review belongs to a different research task")
            if review.reviewer_agent_id == review.target_agent_id:
                raise ValueError("Self-review is not permitted")
            self.audit_store.save_review(review)

        analysis_by_agent = {analysis.agent_id: analysis for analysis in analyses}
        agent_by_id = {agent.agent_id: agent for agent in self.agents}
        rebuttal_jobs = []
        for review in reviews:
            target_agent = agent_by_id[review.target_agent_id]
            rebut_method = getattr(target_agent, "rebut", None)
            if callable(rebut_method):
                rebuttal_jobs.append(
                    rebut_method(task, review, analysis_by_agent[review.target_agent_id])
                )
        rebuttal_results = await asyncio.gather(*rebuttal_jobs) if rebuttal_jobs else []
        rebuttals = [item for item in rebuttal_results if item is not None]
        for rebuttal in rebuttals:
            if rebuttal.task_id != task.task_id:
                raise ValueError("Rebuttal belongs to a different research task")
            if rebuttal.agent_id not in agent_ids or rebuttal.review_agent_id not in agent_ids:
                raise ValueError("Rebuttal references an unknown research agent")
            if rebuttal.agent_id == rebuttal.review_agent_id:
                raise ValueError("An agent cannot rebut its own review")
            if not any(
                review.reviewer_agent_id == rebuttal.review_agent_id
                and review.target_agent_id == rebuttal.agent_id
                for review in reviews
            ):
                raise ValueError("Rebuttal does not correspond to a recorded peer review")

        consensus = summarize_consensus(analyses, reviews)
        debate = DebateRound(
            task_id=task.task_id,
            round_number=1,
            analyses=analyses,
            reviews=reviews,
            rebuttals=rebuttals,
        )
        self.audit_store.save_debate_round(debate)
        for analysis in analyses:
            self.audit_store.save_analysis(analysis)

        decision = await self.supervisor.decide(task, analyses, reviews, consensus)
        if decision.task_id != task.task_id:
            raise ValueError("Supervisor decision belongs to a different research task")
        self.audit_store.save_supervisor_decision(decision)

        report = build_research_report(task, analyses, consensus, decision)
        return ResearchRunResult(
            analyses=analyses,
            reviews=reviews,
            rebuttals=rebuttals,
            consensus=consensus,
            decision=decision,
            report=report,
            markdown_report=render_research_report(report),
        )
