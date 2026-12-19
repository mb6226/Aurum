# Aurum — System Architecture

## Architecture goals

Aurum is a multi-agent financial intelligence, quantitative research, and investment decision-support platform. It is not a single chatbot with a collection of tools. Specialist agents own bounded research responsibilities and collaborate through explicit, auditable contracts.

## Logical layers

1. **Ingestion:** provider adapters retrieve market prices, corporate/fundamental data, macroeconomic series, and news.
2. **Normalization and quality:** validate schemas, timestamps, currencies, units, missing values, duplicates, and source metadata.
3. **Storage:** persist raw observations and normalized datasets with point-in-time availability metadata.
4. **Deterministic research services:** technical indicators, fundamentals, macro series, statistics, quantitative models, portfolio exposures, and risk calculations.
5. **Specialist agents:** interpret evidence, formulate hypotheses, ask for additional analysis, and produce structured research outputs.
6. **Collaboration layer:** peer review, structured debate, rebuttals, and consensus reporting. Disagreement is retained rather than averaged away.
7. **Supervisor / committee:** route tasks, request revisions, adjudicate unresolved conflicts, and produce a traceable synthesis.
8. **Presentation and audit:** publish reports with evidence references, timestamps, input snapshots, and model/version metadata.

## Agent topology

### Phase A — Financial Market Intelligence

- Data Agent
- News Agent
- Event Detection Agent
- Macro Agent
- Technical Agent
- Fundamental Agent
- Sentiment Agent
- Market Regime Agent
- Supervisor Agent

### Phase B — Quantitative Research

- Quant Research Agent
- Statistical Analysis Agent
- Time Series Agent
- Volatility Agent
- Correlation Agent
- Anomaly Detection Agent
- Machine Learning Agent
- Strategy Research Agent
- Backtesting Agent
- Model Validation Agent

### Phase C — Investment Research / Decision Support

- Chief Investment Agent
- Macro Strategist
- Equity Research Agent
- Crypto Research Agent
- Quant Research Agent
- Portfolio Analyst
- Risk Manager
- Scenario Analyst
- Investment Committee

The catalog is a role registry, not a claim that every role is already backed by a production LLM. Agents are implemented incrementally behind the same contracts.

## Collaboration protocol

Each research task follows a controlled lifecycle:

1. **Independent analysis:** assigned specialists receive the same versioned task context and produce independent findings.
2. **Evidence hand-off:** agents share structured findings and source references, not untraceable free-form conclusions.
3. **Peer review:** reviewers inspect assumptions, evidence quality, calculation provenance, omissions, and counter-evidence.
4. **Debate:** challenged agents may submit a rebuttal or revised analysis. Debate rounds and their inputs are persisted.
5. **Consensus report:** the system reports the distribution of stances and the evidence behind each stance. A vote is a summary of agent positions, not proof of correctness.
6. **Supervisor adjudication:** unresolved conflicts are escalated. The supervisor may request more data or leave the question unresolved.
7. **Independent risk review:** risk findings cannot be overridden by a simple majority vote.

### Non-negotiable collaboration rules

- No forced consensus. Preserve minority views and unresolved objections.
- Evidence quality outranks vote count. Every material claim should link to a source or deterministic calculation.
- An agent cannot review its own work as an independent peer.
- Reviewers must identify concrete concerns and missing evidence.
- The supervisor cannot silently delete dissent or rewrite evidence.
- Critical data-quality or risk objections block a confident final conclusion until explicitly resolved or disclosed.
- Agent outputs, prompts/model versions, tool calls, review rounds, and adjudication decisions must be auditable.

## Typed agent contracts

The initial contracts live in `src/aurum/agents/contracts.py`. The role registry lives in `catalog.py`; the deterministic deliberation summary lives in `deliberation.py`. LLM/provider adapters and graph orchestration are separate layers and will be added only after contracts and tests are stable.

Core objects:
- `ResearchTask`: objective, market, phase, time horizon, and immutable context references.
- `EvidenceItem`: source, observation time, availability time, and claim.
- `AgentAnalysis`: agent identity, stance, findings, evidence, confidence, and limitations.
- `PeerReview`: reviewer, target, verdict, concerns, and requested evidence.
- `DebateRound`: analyses, reviews, rebuttals, and round number.
- `ConsensusSummary`: stance distribution, leading stance, dissent, and whether the result is contested.

## Data correctness

- Store event time and the time the information became available to the system.
- Use point-in-time datasets for historical research.
- Avoid look-ahead bias, survivorship bias, and training/test contamination.
- Track provider, instrument identifier, currency, timezone, frequency, and units.
- Keep raw source data immutable where practical; version transformations.

## LLM and calculation boundaries

LLMs may summarize documents, extract claims, explain computed metrics, and coordinate research. They must not be the source of truth for prices, returns, indicators, statistical tests, position sizing, or risk limits. Those values must come from deterministic, tested code.

## Security

- Keep credentials in environment variables or a secret manager.
- Never commit API keys, tokens, private datasets, or personal account information.
- Apply least-privilege access to data providers and infrastructure.
- Log tool actions and data provenance without logging secrets.

## Implementation sequence

1. Stabilize six-market ingestion and deterministic calculations.
2. Land typed agent contracts, role catalog, peer-review/debate summaries, and unit tests.
3. Implement Phase A specialist services and their data/tool adapters.
4. Add LangGraph orchestration for bounded task delegation, review loops, and supervisor escalation.
5. Add Phase B experiment services and validation.
6. Add Phase C portfolio, scenario, and investment-committee workflows.

The six initial M1 markets are DJ30, EURUSD, USDINDEX, WTI, XAUUSD, and BTCUSD. M1 source data must be retained; higher timeframes should be derived as additional views, not replacements.

The initial Phase A composition currently instantiates eight deterministic specialists: Data, News, Event Detection, Macro, Technical, Sentiment, Market Regime, and Fundamental. Event Detection applies a transparent keyword taxonomy to source-attributed news, retains matched terms and point-in-time timestamps, and never infers market direction or causality. The Fundamental Agent uses explicit asset-class applicability rather than applying equity valuation ratios to every instrument:

| Market | Initial asset class |
|---|---|
| DJ30 | Equity index |
| EURUSD | Foreign exchange |
| USDINDEX | Currency index |
| WTI | Energy commodity |
| XAUUSD | Precious metal |
| BTCUSD | Crypto |

Fundamental observations must declare applicable markets or asset classes and retain observation/availability timestamps. Missing provider data is reported as insufficient data; the agent does not fabricate values or infer a directional stance from metric presence alone.
