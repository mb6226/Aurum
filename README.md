# Aurum

**AI-powered financial market intelligence, quantitative research, and investment decision support.**

Aurum is an extensible research platform designed to evolve in three stages:

1. **Market Intelligence** — collect, validate, and explain market, macroeconomic, fundamental, and news data.
2. **Quantitative Research** — test measurable hypotheses with reproducible statistical analysis, models, and backtests.
3. **Investment Research** — combine evidence into transparent investment theses, scenarios, portfolio analysis, and risk assessments.

The project starts as a research and decision-support system. It does **not** execute live trades.

## Guiding principles

- **Evidence first:** every material conclusion should be traceable to data and sources.
- **Deterministic finance:** calculations, indicators, portfolio constraints, and risk checks belong in tested Python code—not free-form LLM output.
- **Reproducibility:** record timestamps, data provenance, parameters, and model versions.
- **Point-in-time correctness:** prevent look-ahead bias, survivorship bias, and data leakage.
- **Risk-aware by design:** keep risk controls independent from language-model agents.
- **Human oversight:** investment decisions remain with the user.

## Project status

🚧 **Early development — Phase A foundation**

The repository currently contains the initial project scaffold and architecture direction. Data providers, agents, quantitative models, and production workflows will be added incrementally with tests.

## Planned architecture

```text
                 User Interface / API
                          |
                  Orchestration Layer
                          |
             +------------+------------+
             |                         |
        Agent Layer               Quant Engine
             |                         |
             +------------+------------+
                          |
                    Data Platform
                          |
        +-----------------+-----------------+
        |                 |                 |
    Market Data        News Data       Financial Data
        |                 |                 |
        +-----------------+-----------------+
                          |
                  Storage & Observability
```

## Initial technology direction

| Area | Initial choice |
|---|---|
| Language | Python 3.11+ |
| API | FastAPI |
| Data processing | Polars, with Pandas interoperability |
| Numerical analysis | NumPy, SciPy |
| Statistics | Statsmodels |
| Machine learning | Scikit-learn |
| Persistence | PostgreSQL (TimescaleDB when needed) |
| Agent orchestration | LangGraph (introduced when justified) |
| Testing | Pytest |
| Quality | Ruff, mypy |

Dependencies will be introduced only when a working feature needs them.

## Repository layout

```text
.
├── config/                 # Runtime configuration examples
├── docs/                   # Architecture and development notes
├── src/aurum/               # Application package
│   ├── agents/              # Research agents (future)
│   ├── data/                # Data ingestion and validation (future)
│   ├── intelligence/        # Market intelligence workflows (future)
│   ├── quantitative/        # Statistical and quantitative tools (future)
│   ├── research/            # Research synthesis (future)
│   └── risk/                # Independent risk controls (future)
└── tests/                   # Automated tests
```

## Getting started

### 1. Create an environment

```bash
python -m venv .venv
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
```

### 2. Install the project

```bash
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

### 3. Run checks

```bash
pytest
ruff check .
ruff format --check .
```

Copy `.env.example` to `.env` when provider credentials are needed. Never commit secrets or real account credentials.

## Development roadmap

- [ ] **Phase A — Market Intelligence:** provider interfaces, normalized market data, news ingestion, macro/fundamental/technical analysis, source-aware reports.
- [ ] **Phase B — Quantitative Research:** hypothesis registry, point-in-time datasets, statistical testing, regime/volatility analysis, backtesting, model validation.
- [ ] **Phase C — Investment Research:** investment theses, scenario analysis, portfolio impact, independent risk review, human-approved decision support.

See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Disclaimer

Aurum is a software research project for informational and analytical purposes. It is not investment, legal, or tax advice. Financial markets involve risk; outputs may be incomplete or wrong. Validate data and conclusions independently. No live-trading capability is provided by this initial scaffold.

## License

The project is currently **all rights reserved** until a license is explicitly selected.
