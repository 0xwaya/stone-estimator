# Stone Estimator

Estimating and quoting for stone and countertop contractors. A job goes in (customer, material, pieces and square footage, edges, cutouts, backsplash, removal) and a priced, branded quote PDF comes out, approved by a person before it is sent.

- Multi-tenant: each company has its own price book, terms and branding.
- Pricing and review are deterministic code. An AI model is used only to turn free-text intake into a draft that the user confirms.
- Branding is applied only at render time, from the tenant's `BrandProfile`.

Built with **Python 3.12+ and FastAPI** (a Next.js app was considered and dropped).

Status (Nov 18, 2026): prototype. Pricing engine (rate and cost-plus, integer cents), tax treatment, deposit terms, Corian rule, quote PDF render, tenant-scoped database, per-tenant API keys, and the quote save/approve/PDF routes are implemented and tested; past quotes are reproduced to the cent. Intake and deployment are next. `POST /v1/estimate/check` still prices without saving and without an API key.

> **Tax logic: CPA must confirm before it ships. Not tax or legal advice.** See [docs/production-plan.md#sales-tax](docs/production-plan.md#sales-tax).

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
alembic upgrade head            # creates the local SQLite database (STONE_ESTIMATOR_DATABASE_URL)
uvicorn stone_estimator.main:app --reload
```

Then open http://127.0.0.1:8000/docs. Endpoints:

- `GET /health` (public)
- `POST /v1/estimate/check`: validates and prices an estimate request without saving it and without an API key. Returns priced line items, deposit schedule, tax treatment with the CPA note, cash/Zelle and card totals, and warnings (for example a Corian spec quoted as Carrara-look quartz).
- `POST /v1/quotes`: same JSON body as the check endpoint. Prices it again and stores a draft. The row keeps the price-list id and the inputs, so a later PDF is the saved quote, not a new price.
- `GET /v1/quotes` and `GET /v1/quotes/{id}`: the tenant's quotes.
- `POST /v1/quotes/{id}/approve`: human approval. A high-severity review flag refuses it.
- `GET /v1/quotes/{id}/pdf`: an approved quote. `?draft=true` returns a watermarked draft instead.

Quote routes require `X-API-Key`. Create a key (the tenant row must already exist) and copy the one line it prints; it is not stored and is not shown again:

```bash
python -m stone_estimator.keys create --tenant example --name "estimator laptop"
python -m stone_estimator.keys revoke --tenant example --key-id 1
```

A key looks like `sek.<tenant_id>.<secret>`. Send it as `X-API-Key`. A missing, wrong, or revoked key is `401`. Another tenant's quote is `404`.

Example (fake `example` tenant):

```bash
curl -s localhost:8000/v1/estimate/check -H 'content-type: application/json' -d '{
  "tenant_id": "example", "customer": {"name": "Test"}, "project_name": "Demo",
  "project_address": "1 Example St", "project_state": "OH", "material_category": "quartz",
  "material_name": "Example White", "thickness": "3cm", "sq_ft_override": 40,
  "rate_cents_per_sq_ft": 5500, "addons": {"kitchen_sink_cutout": 1}}'
```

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
├── alembic.ini, migrations/        # database migrations
├── data/
│   ├── branding/kit-placeholder.yaml   # branding-kit slots (kit not located yet)
│   ├── tax/rates.yaml                  # state/county sales-tax rates (CPA to confirm)
│   └── tenants/<id>/                   # pricebook.yaml (+ branding.yaml for the fake tenant)
├── HANDOFF.md, STATUS.md, docs/production-plan.md
├── pyproject.toml                  # pinned dependencies, ruff and pytest config
├── src/stone_estimator/
│   ├── main.py, config.py
│   ├── api/estimate.py             # POST /v1/estimate/check
│   ├── api/quotes.py               # save, list, get, approve, PDF
│   ├── keys.py                     # hashed tenant API keys; python -m stone_estimator.keys
│   ├── db/                         # SQLAlchemy models, session, tenant-scoped repository
│   └── pipeline/                   # models, materials, terms, pricebook, pricing, tax,
│                                   # review, render, intake (stub)
└── tests/                          # unit, golden past quotes, tax, render, db, api, guards
```

Branding is applied only when a PDF is rendered, from the tenant's branding config. Real tenants' branding lives outside this repo: point `STONE_ESTIMATOR_DATA_DIR` at a directory with `tenants/<id>/branding.yaml`.

## Configuration

Settings are read from environment variables prefixed with `STONE_ESTIMATOR_` (or a local `.env` file):

| Variable | Default | Notes |
|---|---|---|
| `STONE_ESTIMATOR_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `STONE_ESTIMATOR_LOG_LEVEL` | `INFO` | |
| `STONE_ESTIMATOR_DATA_DIR` | `data` | Tax rates and per-tenant price books / branding |
| `STONE_ESTIMATOR_DATABASE_URL` | `sqlite:///./stone_estimator.db` | Use `postgresql+psycopg://...` in production (`pip install -e '.[postgres]'`) |
