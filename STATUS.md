# STATUS

Coordination board for agents working from [HANDOFF.md](HANDOFF.md). Claim a row before you start, update it when your status changes, and link your issue and branch. Don't edit other agents' rows. Nobody pushes to `main`; Edward merges.

Stack: Python 3.12+ / FastAPI. The Next.js direction was dropped on Nov 17, 2026.

Status values: `open`, `claimed`, `in progress`, `blocked`, `ready for review`, `done`.

| WS | Workstream | Branch | Owner (agent) | Status | Issue | Last update (ET) | Notes |
|---|---|---|---|---|---|---|---|
| WS1 | Intake API | `feat/intake` | | open | | | `parse_intake` still a stub |
| WS2 | Pricing and review | `scaffold/fastapi` | 0xwaya Bot | ready for review | | Nov 17, 2026 | Rate + cost-plus pricing, dated price lists, overrides, tax treatment, review flags. 8 past quotes reproduced to the cent; 3 xfail with reasons. Tax: CPA must confirm before it ships |
| WS3 | PDF render | `scaffold/fastapi` | 0xwaya Bot | ready for review | | Nov 17, 2026 | ReportLab; branding only from the tenant's branding config at render time; refuses unapproved quotes |
| WS4 | Platform: tenants, persistence, auth, API | `feat/quote-lifecycle` | 0xwaya Bot | ready for review | | Nov 18, 2026 | API keys hashed with sha256 and shown once. Quote save, list, get, approve, and PDF. `/health` and `/v1/estimate/check` stay session-free. Dockerfile still open |
| WS5 | Tests and CI | `feat/ci` | | open | | | Suite green locally (ruff + pytest); CI workflow unchanged |
| WS6 | Postgres tenant isolation | `feat/postgres-rls` | 0xwaya Bot | done | | Nov 17, 2026 | FORCE RLS on tenant-scoped tables, non-owner role `stone_estimator_app`, per-transaction `app.tenant_id`. Postgres tests skip without a server. docker-compose and CI service added |

## Done on Nov 18, 2026

- Quote lifecycle API and per-tenant API keys (`feat/quote-lifecycle`): `POST/GET /v1/quotes`, approve, PDF, sha256 keys, Alembic migration with forced RLS on `api_keys`.

## Done on Nov 17, 2026

- Docs aligned on Python + FastAPI; tax section with CPA flag; branding-kit placeholder.
- First tenant's price book imported from Stone Bot's price lists (`data/tenants/t001/pricebook.yaml`, unconfirmed).
- Ohio tax treatment and Q4 2026 county rates (`data/tax/rates.yaml`).
- Postgres row-level security on tenant-scoped tables (`feat/postgres-rls`).

## Waiting on Edward

Large-job (60/40) size cutoff · new-vs-repeat customer field · Chevron category and price · marble band · branding kit location · CPA review · county coverage · deploy target.

## Contract changes

- `price_quote(request, book, tax_table)` replaces `price_quote(request, rates)`.
- `review_quote(quote, book)` replaces `review_quote(quote, rates)`.
- `render_quote_pdf(quote, brand, allow_draft=False)`.
- Quote routes require header `X-API-Key` (`sek.<tenant_id>.<secret>`). The database stores the sha256 of the full key. `GET /health` and `POST /v1/estimate/check` do not.
- `QuoteRequest` gained optional fields: `project_county`, `quote_date`, `pricing_mode`, `rate_cents_per_sq_ft`, `slab_unit_cost_cents`, `supplier_tax_bps`, `custom_items`, `sale_type`, `customer_type`, `property_use`, `business_fixture`, `tax_treatment_override`, `terms_override`.
- `TermsKind` moved to `pipeline/models.py` (still re-exported from `pipeline/terms.py`).
