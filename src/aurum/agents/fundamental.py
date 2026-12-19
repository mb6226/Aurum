"""Asset-aware fundamental context specialist for cross-asset Phase A research."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Protocol

from pydantic import Field, model_validator

from aurum.agents.contracts import (
    AgentAnalysis,
    AgentFinding,
    EvidenceItem,
    PeerReview,
    ResearchPhase,
    ResearchTask,
    ReviewVerdict,
    Stance,
    StrictModel,
)


class AssetClass(StrEnum):
    EQUITY_INDEX = "equity_index"
    FX = "foreign_exchange"
    CURRENCY_INDEX = "currency_index"
    ENERGY = "energy_commodity"
    PRECIOUS_METAL = "precious_metal"
    CRYPTO = "crypto"


MARKET_ASSET_CLASSES: dict[str, AssetClass] = {
    "DJ30": AssetClass.EQUITY_INDEX,
    "EURUSD": AssetClass.FX,
    "USDINDEX": AssetClass.CURRENCY_INDEX,
    "WTI": AssetClass.ENERGY,
    "XAUUSD": AssetClass.PRECIOUS_METAL,
    "BTCUSD": AssetClass.CRYPTO,
}


class FundamentalRecord(StrictModel):
    """Source-attributed fundamental observation with explicit applicability."""

    observation_id: str
    metric: str
    value: float
    unit: str
    source: str
    observed_at: datetime
    available_at: datetime
    asset_classes: list[AssetClass] = Field(default_factory=list)
    markets: list[str] = Field(default_factory=list)
    url: str | None = None

    @model_validator(mode="after")
    def validate_applicability_and_timing(self) -> FundamentalRecord:
        if not self.asset_classes and not self.markets:
            raise ValueError("Fundamental observations must declare asset_classes or markets")
        if self.available_at < self.observed_at:
            raise ValueError("available_at cannot be earlier than observed_at")
        return self


class FundamentalProvider(Protocol):
    def fetch(self, market: str) -> list[FundamentalRecord]: ...


class FundamentalAgent:
    """Collect applicable fundamental drivers without imposing equity valuation on all assets."""

    agent_id = "fundamental"
    agent_name = "Fundamental Agent"

    def __init__(self, provider: FundamentalProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Fundamental Agent requires task.market")
        market = task.market.upper()
        asset_class = MARKET_ASSET_CLASSES.get(market)
        if asset_class is None:
            raise ValueError(f"No asset-class mapping configured for {market}")
        supplied = self.provider.fetch(market)
        records = [
            record
            for record in supplied
            if (not record.markets or market in {item.upper() for item in record.markets})
            and (not record.asset_classes or asset_class in record.asset_classes)
        ]
        evidence = [
            EvidenceItem(
                evidence_id=f"fundamental:{record.observation_id}",
                source=record.source,
                claim=f"{record.metric}={record.value} {record.unit} ({asset_class.value})",
                observed_at=record.observed_at,
                available_at=record.available_at,
                data_ref=record.url or f"fundamental:{record.observation_id}",
                methodology=(
                    "Provider-supplied cross-asset fundamental observation; "
                    "filtered by declared market and asset-class applicability."
                ),
            )
            for record in records
        ]
        stance = Stance.NEUTRAL if records else Stance.INSUFFICIENT_DATA
        summary = (
            f"Collected {len(records)} applicable fundamental observation(s) for {market} "
            f"({asset_class.value}). No valuation multiple or directional impact is inferred."
        )
        limitations = (
            ["Provider returned no applicable fundamental observations."]
            if not records
            else [
                "Observations are descriptive; valuation and causal interpretation require "
                "additional asset-specific models and context."
            ]
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.INTELLIGENCE,
            market=market,
            stance=stance,
            summary=summary,
            findings=[
                AgentFinding(
                    finding_id=f"fundamental-finding:{task.task_id}",
                    statement=summary,
                    stance=stance,
                    evidence_ids=[item.evidence_id for item in evidence],
                    caveats=limitations,
                )
            ],
            evidence=evidence,
            confidence=0.75 if records else 0.0,
            limitations=limitations,
            model_version="asset-aware-fundamental-v1",
        )

    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview:
        known = {item.evidence_id for item in target.evidence}
        dangling = sorted(
            {
                ref
                for finding in target.findings
                for ref in finding.evidence_ids
                if ref not in known
            }
        )
        return PeerReview(
            task_id=task.task_id,
            reviewer_agent_id=self.agent_id,
            target_agent_id=target.agent_id,
            verdict=ReviewVerdict.REQUEST_EVIDENCE if dangling else ReviewVerdict.ACCEPT,
            rationale=(
                "Finding references are not backed by evidence in the analysis."
                if dangling
                else "All finding evidence references resolve within the analysis."
            ),
            missing_evidence=dangling,
        )
