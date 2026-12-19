"""Evidence-first Markdown and JSON research report rendering."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from aurum.agents.contracts import (
    AgentAnalysis,
    ConsensusSummary,
    ResearchTask,
    SupervisorDecision,
)


def build_research_report(
    task: ResearchTask,
    analyses: list[AgentAnalysis],
    consensus: ConsensusSummary,
    decision: SupervisorDecision,
    *,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Build a reproducible report payload while preserving dissent and provenance."""
    if not analyses:
        raise ValueError("A research report requires at least one specialist analysis")
    if consensus.task_id != task.task_id or decision.task_id != task.task_id:
        raise ValueError("Task, consensus, and Supervisor decision IDs must match")

    agent_ids: set[str] = set()
    for analysis in analyses:
        if analysis.task_id != task.task_id:
            raise ValueError("Every analysis must belong to the report task")
        if analysis.agent_id in agent_ids:
            raise ValueError(f"Duplicate specialist analysis: {analysis.agent_id}")
        agent_ids.add(analysis.agent_id)

    if set(consensus.participating_agents) != agent_ids:
        raise ValueError("Consensus participants must match the report analyses")

    evidence = [
        {
            "agent_id": analysis.agent_id,
            **item.model_dump(mode="json"),
        }
        for analysis in analyses
        for item in analysis.evidence
    ]
    report_time = generated_at or datetime.now(UTC)
    return {
        "schema_version": "1.0",
        "generated_at": report_time.isoformat(),
        "task": task.model_dump(mode="json"),
        "market": task.market,
        "horizon": task.horizon or "unspecified",
        "objective": task.objective,
        "specialist_analyses": [
            analysis.model_dump(mode="json") for analysis in analyses
        ],
        "consensus": consensus.model_dump(mode="json"),
        "supervisor_decision": decision.model_dump(mode="json"),
        "evidence_register": evidence,
        "report_status": (
            "requires_human_review"
            if decision.requires_human_review
            else "research_summary_ready"
        ),
        "limitations": sorted(
            {
                limitation
                for analysis in analyses
                for limitation in analysis.limitations
            }
        ),
        "disclaimer": (
            "Research and decision-support output only. Not a trading signal or "
            "personalized investment advice. Agent agreement does not establish truth."
        ),
    }


def _cell(value: object) -> str:
    """Keep Markdown tables structurally valid for source text containing pipes."""
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_research_report(report: dict[str, Any]) -> str:
    """Render a report payload as a readable, source-linked Markdown document."""
    task = report["task"]
    market = report.get("market") or "Unspecified market"
    consensus = report["consensus"]
    decision = report["supervisor_decision"]
    analyses = report["specialist_analyses"]
    evidence = report["evidence_register"]

    lines = [
        f"# Aurum Research Report — {_cell(market)}",
        "",
        f"- Generated: {report['generated_at']}",
        f"- Horizon: {_cell(report.get('horizon', 'unspecified'))}",
        f"- Objective: {_cell(task['objective'])}",
        f"- Status: **{_cell(report['report_status'])}**",
        "",
        "## Supervisor assessment",
        "",
        _cell(decision["rationale"]),
        "",
        f"- Decision: {_cell(decision['decision'])}",
        f"- Human review required: {decision['requires_human_review']}",
        "- Unresolved disagreements: "
        + (", ".join(decision["unresolved_disagreements"]) or "None recorded"),
        "",
        "## Specialist findings",
        "",
        "| Agent | Stance | Confidence | Evidence items | Summary |",
        "|---|---|---:|---:|---|",
    ]
    for analysis in analyses:
        lines.append(
            f"| {_cell(analysis['agent_name'])} ({_cell(analysis['agent_id'])}) "
            f"| {_cell(analysis['stance'])} | {analysis['confidence']:.2f} "
            f"| {len(analysis['evidence'])} | {_cell(analysis['summary'])} |"
        )

    lines.extend(
        [
            "",
            "## Deliberation",
            "",
            f"- Agreement ratio: {consensus['agreement_ratio']:.2f}",
            f"- Contested: {consensus['contested']}",
            f"- Leading stance: {_cell(consensus['leading_stance'] or 'None')}",
            f"- Dissenting agents: {', '.join(consensus['dissenting_agents']) or 'None'}",
            f"- Blocking reviews: {', '.join(consensus['blocking_reviews']) or 'None'}",
            "",
            "## Evidence register",
            "",
            "| Agent | Source | Claim | Observed at | Available at | Reference |",
            "|---|---|---|---|---|---|",
        ]
    )
    for item in evidence:
        lines.append(
            f"| {_cell(item['agent_id'])} | {_cell(item['source'])} "
            f"| {_cell(item['claim'])} | {_cell(item.get('observed_at') or 'N/A')} "
            f"| {_cell(item['available_at'])} | {_cell(item.get('data_ref') or 'N/A')} |"
        )

    lines.extend(["", "## Limitations", ""])
    limitations = report.get("limitations", [])
    limitation_lines = [f"- {_cell(item)}" for item in limitations]
    lines.extend(limitation_lines or ["- No limitations were supplied."])
    lines.extend(["", f"> {report['disclaimer']}", ""])
    return "\n".join(lines)
