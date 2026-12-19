"""SQLite-backed audit trail for research tasks and agent deliberation."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from aurum.agents.contracts import (
    AgentAnalysis,
    DebateRound,
    PeerReview,
    ResearchTask,
    SupervisorDecision,
)

ModelT = TypeVar("ModelT", bound=BaseModel)


class AuditStore:
    """Persist versioned agent artifacts without losing their structured fields."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS research_tasks (
                    task_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS agent_analyses (
                    task_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (task_id, agent_id)
                );
                CREATE TABLE IF NOT EXISTS peer_reviews (
                    task_id TEXT NOT NULL,
                    reviewer_agent_id TEXT NOT NULL,
                    target_agent_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (task_id, reviewer_agent_id, target_agent_id)
                );
                CREATE TABLE IF NOT EXISTS debate_rounds (
                    task_id TEXT NOT NULL,
                    round_number INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (task_id, round_number)
                );
                CREATE TABLE IF NOT EXISTS supervisor_decisions (
                    task_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

    @staticmethod
    def _payload(model: BaseModel) -> str:
        return model.model_dump_json()

    def save_task(self, task: ResearchTask) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO research_tasks(task_id, payload) VALUES (?, ?)
                ON CONFLICT(task_id) DO UPDATE SET payload=excluded.payload""",
                (task.task_id, self._payload(task)),
            )

    def save_analysis(self, analysis: AgentAnalysis) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO agent_analyses(task_id, agent_id, payload)
                VALUES (?, ?, ?)
                ON CONFLICT(task_id, agent_id) DO UPDATE SET payload=excluded.payload""",
                (analysis.task_id, analysis.agent_id, self._payload(analysis)),
            )

    def save_review(self, review: PeerReview) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO peer_reviews(
                    task_id, reviewer_agent_id, target_agent_id, payload
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(task_id, reviewer_agent_id, target_agent_id)
                DO UPDATE SET payload=excluded.payload""",
                (
                    review.task_id,
                    review.reviewer_agent_id,
                    review.target_agent_id,
                    self._payload(review),
                ),
            )

    def save_debate_round(self, debate_round: DebateRound) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO debate_rounds(task_id, round_number, payload)
                VALUES (?, ?, ?)
                ON CONFLICT(task_id, round_number) DO UPDATE SET payload=excluded.payload""",
                (
                    debate_round.task_id,
                    debate_round.round_number,
                    self._payload(debate_round),
                ),
            )

    def save_supervisor_decision(self, decision: SupervisorDecision) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO supervisor_decisions(task_id, payload) VALUES (?, ?)
                ON CONFLICT(task_id) DO UPDATE SET payload=excluded.payload""",
                (decision.task_id, self._payload(decision)),
            )

    def list_artifacts(self, task_id: str) -> dict[str, list[dict[str, object]]]:
        """Return decoded records for audit/reporting; never return raw SQL rows."""
        tables = {
            "analyses": ("agent_analyses", "agent_id"),
            "reviews": ("peer_reviews", "reviewer_agent_id"),
            "debate_rounds": ("debate_rounds", "round_number"),
        }
        result: dict[str, list[dict[str, object]]] = {}
        with self._connect() as connection:
            task = connection.execute(
                "SELECT payload FROM research_tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            result["task"] = [json.loads(task["payload"])] if task else []
            for key, (table, order_column) in tables.items():
                rows = connection.execute(
                    f"SELECT payload FROM {table} WHERE task_id = ? ORDER BY {order_column}",
                    (task_id,),
                ).fetchall()
                result[key] = [json.loads(row["payload"]) for row in rows]
            decision = connection.execute(
                "SELECT payload FROM supervisor_decisions WHERE task_id = ?", (task_id,)
            ).fetchone()
            result["supervisor_decisions"] = (
                [json.loads(decision["payload"])] if decision else []
            )
        return result
