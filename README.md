# Stone Estimator

Estimating and quoting for stone and countertop contractors. A job goes in (customer, material, pieces and square footage, edges, cutouts, backsplash, removal) and a priced, branded quote PDF comes out, approved by a person before it is sent.

- Multi-tenant: each company has its own price book, terms and branding.
- Pricing and review are deterministic code. An AI model is used only to turn free-text intake into a draft that the user confirms.
- Branding is applied only at render time, from the tenant's `BrandProfile`.

Status: scaffold. Deposit terms and the material substitution rule are implemented and tested; intake, pricing, review and render are typed stubs.

- Build instructions for coding agents: [HANDOFF.md](HANDOFF.md)
- Coordination board: [STATUS.md](STATUS.md)
- Product and production plan: [docs/production-plan.md](docs/production-plan.md)

## Requirements

- Python 3.12 or newer

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env   # optional; holds no secrets
```

## Run

```bash
uvicorn stone_estimator.main:app --reload
```

Then open http://127.0.0.1:8000/health or the API docs at http://127.0.0.1:8000/docs.

## Test and lint

```bash
pytest
ruff check .
ruff format --check .
```

## Project layout

```text
.
├── .github/workflows/ci.yml        # ruff + pytest on Python 3.12 and 3.13
├── .env.example                    # settings names, no secrets
├── HANDOFF.md                      # build instructions for coding agents
├── STATUS.md                       # workstream claims and status
├── docs/production-plan.md         # product and production plan
├── pyproject.toml                  # pinned dependencies, ruff and pytest config
├── src/stone_estimator/
│   ├── __init__.py                 # package version
│   ├── config.py                   # pydantic-settings (STONE_ESTIMATOR_* env vars)
│   ├── main.py                     # FastAPI app, GET /health
│   └── pipeline/
│       ├── __init__.py             # intake -> pricing -> review -> render
│       ├── models.py               # QuoteRequest, LineItem, Quote, BrandProfile, ...
│       ├── materials.py            # material substitution rule (implemented)
│       ├── terms.py                # deposit templates and installment math (implemented)
│       ├── intake.py               # form or free text -> draft QuoteRequest
│       ├── pricing.py              # deterministic pricing, integer cents
│       ├── review.py               # deterministic sanity flags before approval
│       └── render.py               # branded quote PDF from a BrandProfile
└── tests/
    ├── test_health.py
    ├── test_materials.py
    ├── test_pipeline_stubs.py
    └── test_terms.py
```

## Configuration

Settings are read from environment variables prefixed with `STONE_ESTIMATOR_` (or a local `.env` file):

| Variable | Default | Notes |
|---|---|---|
| `STONE_ESTIMATOR_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `STONE_ESTIMATOR_LOG_LEVEL` | `INFO` | |
