# Aurum — System Architecture

## Architecture goals

Aurum will grow from a market-intelligence assistant into a quantitative research and investment decision-support platform. The architecture should support that evolution without coupling financial calculations to LLM behavior.

## Logical layers

1. **Ingestion:** provider adapters retrieve market prices, corporate/fundamental data, macroeconomic series, and news.
2. **Normalization and quality:** validate schemas, timestamps, currencies, units, missing values, duplicates, and source metadata.
3. **Storage:** persist raw observations and normalized datasets with point-in-time availability metadata.
4. **Research services:** deterministic technical, fundamental, macro, statistical, and quantitative analysis.
5. **Agent orchestration:** LLM-powered agents interpret evidence, formulate questions, and coordinate tools. Agents do not invent or silently alter numeric results.
6. **Decision support:** synthesize scenarios and research findings with explicit uncertainty and counter-evidence.
7. **Risk controls:** independently calculate exposures and enforce configured constraints.
8. **Presentation and audit:** publish reports with citations, timestamps, input snapshots, and model/version metadata.

## Agent boundaries

Agents should have narrow responsibilities and typed inputs/outputs. A supervisor may delegate work, but it must preserve disagreements and uncertainty rather than forcing artificial consensus.

## Data correctness

- Store event time and the time the information became available to the system.
- Use point-in-time datasets for historical research.
- Avoid look-ahead bias, survivorship bias, and training/test contamination.
- Track provider, instrument identifier, currency, timezone, frequency, and units.
- Keep raw source data immutable where practical; version transformations.

## LLM boundaries

LLMs may summarize documents, extract claims, explain computed metrics, and coordinate research. They must not be the source of truth for prices, returns, indicators, statistical tests, position sizing, or risk limits. Those values must come from deterministic, tested code.

## Security

- Keep credentials in environment variables or a secret manager.
- Never commit API keys, tokens, private datasets, or personal account information.
- Apply least-privilege access to data providers and infrastructure.
- Log tool actions and data provenance without logging secrets.

## Initial implementation sequence

Start with configuration, domain models, provider interfaces, and data validation. Add one data source and one report workflow before introducing a large multi-agent topology.
