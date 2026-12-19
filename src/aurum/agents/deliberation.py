"""Deterministic summaries for peer review and multi-agent deliberation."""

from __future__ import annotations

from collections import Counter

from aurum.agents.contracts import (
    AgentAnalysis,
    ConsensusSummary,
    PeerReview,
    ReviewVerdict,
    Stance,
)


_ACTIONABLE_REVIEWS = {ReviewVerdict.BLOCK, ReviewVerdict.REQUEST_EVIDENCE}


def summarize_consensus(
    analyses: list[AgentAnalysis], reviews: list[PeerReview] | None = None
) -> ConsensusSummary:
    """Summarize agent positions without treating majority as factual truth."""
    if not analyses:
        raise ValueError("At least one agent analysis is required")

    task_ids = {analysis.task_id for analysis in analyses}
    if len(task_ids) != 1:
        raise ValueError("All analyses must belong to the same research task")

    task_id = next(iter(task_ids))
    counts = Counter(analysis.stance.value for analysis in analyses)
    ranked = counts.most_common()
    leading = Stance(ranked[0][0])
    agreement = ranked[0][1] / len(analyses)
    contested = agreement < 0.6 or len(ranked) > 1
    dissenters = [
        analysis.agent_id for analysis in analyses if analysis.stance != leading
    ]
    blocking_reviews = [
        f"{review.reviewer_agent_id}->{review.target_agent_id}: {review.verdict.value}"
        for review in (reviews or [])
        if review.task_id == task_id and review.verdict in _ACTIONABLE_REVIEWS
    ]

    return ConsensusSummary(
        task_id=task_id,
        participating_agents=[analysis.agent_id for analysis in analyses],
        stance_counts=dict(counts),
        leading_stance=leading,
        agreement_ratio=agreement,
        contested=contested or bool(blocking_reviews),
        dissenting_agents=dissenters,
        blocking_reviews=blocking_reviews,
    )
