# STATUS

Coordination board for agents working from [HANDOFF.md](HANDOFF.md). Claim a row before you start, update it when your status changes, and link your issue and branch. Don't edit other agents' rows. Nobody pushes to `main`; Edward merges.

Stack: Python 3.12+ / FastAPI on `main`. The Next.js direction was dropped on Nov 17, 2026. The shop pages are live at https://stone-estimator.vercel.app (deployed from `main`). There is no hosted Postgres yet, so quote save and supplier-catalog import do not persist in production.

## Current state (Nov 19, 2026)

Done and on this branch (not merged):

- `/estimate` loads the active price-book sell band and add-on prices. The installed price starts at the low end of the band. Enter is the price action, not a reload.
- Intake is length × depth in inches per piece, plus backsplash height in inches. Square feet are computed and each piece is rounded up.
- Header is a solid bar (no blur), does not overflow a 390px screen, and the estimate page links home instead of stacking a second Estimate button.
- `python -m stone_estimator.stone.import_db_catalogs` loads private supplier YAML into `supplier_catalogs` (forced RLS on Postgres). The estimator reads that table when the tenant has rows and otherwise reads the data directory. Tests use synthetic catalogs only.

Still required before the Dec 28, 2026 launch. Edward has to do the items marked **Edward**:

1. **Edward:** Pick Supabase or Neon and set `STONE_ESTIMATOR_DATABASE_URL` (app role) plus `STONE_ESTIMATOR_MIGRATION_DATABASE_URL` (owner). Run `alembic upgrade head`. SQLite on Vercel does not persist.
2. **Edward:** Run the catalog import against the private `STONE_ESTIMATOR_DATA_DIR` for tenant `t001`. Until then, good/better/best stays empty in production. The price-book sell rate for `t001` already loads from the repo without this step.
3. **Edward:** Optional `STONE_ESTIMATOR_DEFAULT_TENANT=t001`. Until then the form opens on the `example` demo book (test rates, 2.5% card fee). `t001` is in the menu.
4. **Edward:** Create an API key (`python -m stone_estimator.keys create --tenant t001`) after the database exists. Saving and PDF need it.
5. **Edward:** Set the larger-job cutoff (`terms.large_job_min_sq_ft` or `large_job_min_cents`). It is still null, so quotes that could be 50/50 or 60/40 stay `needs_review: large-job cutoff unset`.
6. **Edward:** Confirm `data/tenants/t001/pricebook.yaml` (`confirmed_by_owner` is still false). Marble band, Chevron, tear-out, edge upgrades, and backsplash prices are still missing.
7. CPA sign-off before tax copy is treated as final. Branding kit still not located. Stripe payment links are not built. Paste-intake is still a stub. Drawings stay deferred.

Prioritized upgrade plan (after this branch):

| Order | Work | Who |
|---|---|---|
| 1 | Hosted Postgres, migrations, catalog import, API key, default tenant | Edward, steps above |
| 2 | Confirm the t001 price book and set the large-job cutoff | Edward |
| 3 | Stripe card link that charges the displayed card total (cash/Zelle stays the base price) | Code, after the database exists |
| 4 | Tenant branding file outside the repo, applied only at PDF render | Edward provides the file |
| 5 | Marble band, Chevron, backsplash / edge / tear-out prices | Edward, then data |
| 6 | CPA confirmation, then `CPA_CONFIRMED` | Edward + CPA |
| 7 | Paste intake (`parse_intake`) with confirmation before pricing | Code |
| Later | Drawings, slab layout, email, general-contractor trades | After Dec 28 |

Status values: `open`, `claimed`, `in progress`, `blocked`, `ready for review`, `done`.

| WS | Workstream | Branch | Owner (agent) | Status | Issue | Last update (ET) | Notes |
|---|---|---|---|---|---|---|---|
| WS1 | Intake API | `feat/intake` | | open | | | `parse_intake` still a stub |
| WS2 | Pricing and review | `scaffold/fastapi` | 0xwaya Bot | ready for review | | Nov 17, 2026 | Rate + cost-plus pricing, dated price lists, overrides, tax treatment, review flags. 8 past quotes reproduced to the cent; 3 xfail with reasons. Tax: CPA must confirm before it ships |
| WS3 | PDF render | `scaffold/fastapi` | 0xwaya Bot | ready for review | | Nov 17, 2026 | ReportLab; branding only from the tenant's branding config at render time; refuses unapproved quotes |
| WS4 | Platform: tenants, persistence, auth, API | `feat/quote-lifecycle` | 0xwaya Bot | ready for review | | Nov 18, 2026 | API keys hashed with sha256 and shown once. Quote save, list, get, approve, and PDF. `/health` and `/v1/estimate/check` stay session-free. Dockerfile still open |
| WS5 | Tests and CI | `feat/ci` | | open | | | Suite green locally (ruff + pytest); CI workflow unchanged |
| WS6 | Postgres tenant isolation | `feat/postgres-rls` | 0xwaya Bot | done | | Nov 17, 2026 | FORCE RLS on tenant-scoped tables, non-owner role `stone_estimator_app`, per-transaction `app.tenant_id`. Postgres tests skip without a server. docker-compose and CI service added |
| WS7 | Supplier sourcing | `feat/supplier-sourcing` | 0xwaya Bot | in progress | | Nov 18, 2026 | Merged supplier lists (every entry kept; same stone at two prices stays two entries). Ballpark good/better/best for preliminary estimates; final uses the measured takeoff and price book. Catalog rows keep the printed name, price, unit, size, and page; `unit_confidence` is printed or inferred. Verification script checks rows against source PDFs. Tests use synthetic fixtures. Parsed costs stay in `STONE_ESTIMATOR_DATA_DIR`. Blanco import is still open. Drawings stay deferred as a later feature. |
| WS8 | Shop pages: book price, inch intake, catalog DB | `cursor/estimate-intake-upgrade-dfdd` | 0xwaya Bot | ready for review | | Nov 19, 2026 | `/` and `/estimate` on FastAPI. Book sell rate and add-on prices load on the form. Dimensions are inches. `import_db_catalogs` loads private YAML into Postgres (`supplier_catalogs`, forced RLS). Estimator reads the DB when that tenant has rows, else the data dir. Header overflow/blur fixed. Synthetic catalog tests only |

## Product direction (Edward, Nov 18, 2026)

Two products on one shared engine, not two codebases. The shared core is tenants, price books, deposit terms, tax treatment, PDF render, approval, and API keys.

- **Stone estimator:** first product. Ships first, target launch Mon Dec 28, 2026. Next feature is material sourcing with good/better/best tiers from supplier price books. Drawings and layout input come later.
- **General contractor estimator:** phase 2 after the stone launch. Reuses the shared engine and adds trade modules (tile, demo, framing, plumbing, electrical) and job phases. Stone-only logic stays in its own module so this can be added without a rewrite.

## Done on Nov 18, 2026

- Quote lifecycle API and per-tenant API keys (`feat/quote-lifecycle`): `POST/GET /v1/quotes`, approve, PDF, sha256 keys, Alembic migration with forced RLS on `api_keys`.
- Urban Stone card fee set to 3% (300 bps) and deposit rules recorded in that tenant's price book (10 sq ft or less is lump sum; repeat customers 50/50; new contractors or larger jobs 60/40). Those terms apply to every quote. `customer_relationship` (new/repeat) is on the estimate input; `large_job_min_sq_ft` stays null and raises `needs_review: large-job cutoff unset` when it matters.
- Supplier sourcing started on `feat/supplier-sourcing` (local, not pushed): stone module, five slab-list adapters, three-option budgets, tests on synthetic fixtures. Real catalogs live only under the private data directory.
- Edward no longer buys from C&E (Nov 18, 2026). The November 2025 CitiQuartz price lists stay as the price reference and remain in the budget tiers, labeled as CitiQuartz, with the possibly-understated caveat and no automatic adjustment.
- Supplier lists are merged, not winner-takes-all. Every active catalog contributes; the same stone from two suppliers stays two entries, linked by a normalized `match_key`, each with its own price. Budget options are ballpark figures (prices subject to change; confirm with the supplier) and cite the exact printed color name, list, and page, plus `also_available_from`. Tier assignment uses each entry's own price. Cost terciles are used on the merged pool so supplier group letters are not mixed.
- Estimates have a `stage`: `preliminary` (default when no drawing or measured takeoff is attached) or `final`. Preliminary leads with the three ballpark budget options and accepts a rough size (`approx_sq_ft` or linear feet + depth). Final uses the measured takeoff and the price book; budget options are optional. Deposit and card-fee rules are the same in both stages.
- Catalog accuracy (Nov 18, 2026): stored color names and codes are exactly as printed; inferred units and sizes are marked (`unit_confidence: printed | inferred`); derived $/sq ft is stored separately with its derivation. `python -m stone_estimator.stone.verify_catalogs` re-extracts each source list and reports per-list match rates, mismatches, and unparsed rows (names and counts only).

## Done on Nov 17, 2026

- Mont porcelain panels, slabs, and tile are excluded from the catalog and budget tiers (Edward, Nov 18, 2026).
- Daltile duplicate codes with different prices keep the highest price (likely the most recent); the other price is stored in an internal note.
- A missing slab size is left blank and is not guessed. Per-sq-ft items without a size stay in the tiers. Per-slab items without a size are flagged `needs_size_from_rep`, listed in `tenants/<id>/needs-size.csv` for the sales rep, and raise `needs_review: slab size unknown, confirm with sales rep` when that stone is cited on an estimate.

- Docs aligned on Python + FastAPI; tax section with CPA flag; branding-kit placeholder.
- First tenant's price book imported from Stone Bot's price lists (`data/tenants/t001/pricebook.yaml`, unconfirmed).
- Ohio tax treatment and Q4 2026 county rates (`data/tax/rates.yaml`).
- Postgres row-level security on tenant-scoped tables (`feat/postgres-rls`).

## Waiting on Edward

Hosted Postgres (Supabase or Neon) and the two database URLs · `alembic upgrade head` · catalog import for `t001` · API key · optional `STONE_ESTIMATOR_DEFAULT_TENANT=t001` · large-job (60/40) size or dollar cutoff · confirm the t001 price book · Chevron category and price · marble band · branding kit location · CPA review · county coverage · which of the two November 2025 CitiQuartz sheets is current (the non-copy file is the active import for now) · whether to apply a CitiQuartz price adjustment (left at 0; flagged as possibly understated).

The app host is Vercel (https://stone-estimator.vercel.app, from `main`). The database host is still open. Exact commands are in [README.md](README.md) and [docs/production-plan.md](docs/production-plan.md#catalog-import-runbook).

## Contract changes

- `price_quote(request, book, tax_table)` replaces `price_quote(request, rates)`.
- `review_quote(quote, book)` replaces `review_quote(quote, rates)`.
- `render_quote_pdf(quote, brand, allow_draft=False)`.
- Quote routes require header `X-API-Key` (`sek.<tenant_id>.<secret>`). The database stores the sha256 of the full key. `GET /health` and `POST /v1/estimate/check` do not.
- `QuoteRequest` gained optional fields: `project_county`, `quote_date`, `pricing_mode`, `rate_cents_per_sq_ft`, `slab_unit_cost_cents`, `supplier_tax_bps`, `custom_items`, `sale_type`, `customer_type`, `property_use`, `business_fixture`, `tax_treatment_override`, `terms_override`.
- `TermsKind` moved to `pipeline/models.py` (still re-exported from `pipeline/terms.py`).
