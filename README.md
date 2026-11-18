# Stone Estimator

Estimating and quoting for stone and countertop contractors. A job goes in (customer, material, pieces and square footage, edges, cutouts, backsplash, removal) and a priced, branded quote PDF comes out, approved by a person before it is sent.

This is the first product on a shared estimating engine. A general contractor estimator is phase 2 after the stone launch; stone-only logic lives in `src/stone_estimator/stone/` so that product can be added without a rewrite. Drawings and layout input are deferred. The next stone feature is material sourcing: good, better, and best ballpark budget totals from merged supplier price books.

- Multi-tenant: each company has its own price book, terms and branding.
- Pricing and review are deterministic code. An AI model is used only to turn free-text intake into a draft that the user confirms.
- Branding is applied only at render time, from the tenant's `BrandProfile`.

Built with **Python 3.12+ and FastAPI** (a Next.js app was considered and dropped).

Status (Nov 18, 2026): prototype. Pricing engine (rate and cost-plus, integer cents), tax treatment, deposit terms, Corian rule, quote PDF render, tenant-scoped database, per-tenant API keys, and the quote save/approve/PDF routes are implemented and tested; past quotes are reproduced to the cent. Supplier catalogs feed three budget totals on `POST /v1/estimate/check` when present. Intake and deployment are next. That check route still prices without saving and without an API key.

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
- `POST /v1/estimate/check`: validates and prices an estimate request without saving it and without an API key. Send `stage` (`preliminary` or `final`; default is preliminary when no drawing or measured takeoff is attached). A preliminary estimate accepts a rough size (`approx_sq_ft`, or `approx_linear_ft` plus `approx_depth_in`) and leads with three ballpark budget options from merged supplier lists, labeled as subject to change and to be confirmed with the supplier. A final estimate uses a measured takeoff (pieces or `sq_ft_override`) and the price book; budget options are optional. Deposit and card-fee rules are the same in both stages: send `customer_relationship` (`new` or `repeat`) plus `customer_type` (`homeowner`, `contractor`, or `business`) so terms can be picked automatically (lump sum at 10 sq ft or less, 50/50 for a repeat customer, 60/40 for a new contractor or a larger job). A 3% card fee (first tenant) applies only on a Stripe card link; cash or Zelle is the base total. Each budget option cites the exact supplier color name, list, and page, plus an `also_available_from` list when other suppliers carry the same stone. Supplier unit costs are never returned.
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

`STONE_ESTIMATOR_API_KEY` is an optional bootstrap key. When it is set, a matching `X-API-Key` is accepted and only its hash is stored. Leave it empty to disable that path. Do not commit a value.

Example (fake `example` tenant):

```bash
curl -s localhost:8000/v1/estimate/check -H 'content-type: application/json' -d '{
  "tenant_id": "example", "customer": {"name": "Test"}, "project_name": "Demo",
  "project_address": "1 Example St", "project_state": "OH", "material_category": "quartz",
  "material_name": "Example White", "thickness": "3cm", "sq_ft_override": 40,
  "rate_cents_per_sq_ft": 5500, "customer_type": "homeowner",
  "customer_relationship": "repeat", "addons": {"kitchen_sink_cutout": 1}}'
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
│   ├── pipeline/                   # models, materials, terms, pricebook, pricing, tax,
│   │                               # review, render, intake (stub)
│   └── stone/                      # stone-only product module (supplier catalogs, tiers)
└── tests/                          # unit, golden past quotes, tax, render, db, api, guards
```

Branding is applied only when a PDF is rendered, from the tenant's branding config. Real tenants' branding and **supplier cost catalogs** live outside this repo: point `STONE_ESTIMATOR_DATA_DIR` at a directory with `tenants/<id>/branding.yaml` and `tenants/<id>/suppliers/`. Parsed supplier prices are never committed. Tests use synthetic fixtures only.

## Configuration

Settings are read from environment variables prefixed with `STONE_ESTIMATOR_` (or a local `.env` file):

| Variable | Default | Notes |
|---|---|---|
| `STONE_ESTIMATOR_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `STONE_ESTIMATOR_LOG_LEVEL` | `INFO` | |
| `STONE_ESTIMATOR_DATA_DIR` | `data` | Tax rates, per-tenant price books / branding, and (outside the repo) supplier catalogs |
| `STONE_ESTIMATOR_DATABASE_URL` | `sqlite:///./stone_estimator.db` | Use `postgresql+psycopg://...` in production (`pip install -e '.[postgres]'`) |
| `STONE_ESTIMATOR_API_KEY` | empty | Optional bootstrap key. Sent by the client as `X-API-Key`. The app stores only the hash |
