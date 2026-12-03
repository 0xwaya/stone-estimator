# STATUS

Coordination board for agents working from [HANDOFF.md](HANDOFF.md). Claim a row before you start, update it when your status changes, and link your issue and branch. Don't edit other agents' rows. Nobody pushes to `main`; Edward merges.

Stack: Python 3.12+ / FastAPI on `main`. The Next.js direction was dropped on Nov 17, 2026. The shop pages are live at https://stone-estimator.vercel.app (deployed from `main`). Production Postgres is Neon (project "Stone estimator", database `stone_estimator`, one `production` branch). It was checked read-only on Dec 1, 2026; see the Dec 1 update below. Whether the Vercel app is pointed at it has not been checked.

## Update (Dec 3, 2026): job type

`quotes.job_type` (countertops, bathroom, flooring, general_remodel, house_modification) tracks work across trades. Migration `f3c8a1d27b90` adds the column with a check constraint and default `countertops` (existing rows backfill), plus an index on `(tenant_id, job_type)`. Not yet run against Neon: run `alembic upgrade head` with the owner URL after merge. The estimate form has a selector, quotes carry it, and `GET /v1/quotes?job_type=` filters. There is no jobs table and no quote-list page yet. Pricing is unchanged: every job type still prices from the countertop price book.

## Update (Dec 3, 2026): privacy

No privacy policy existed. It is now a public page at `/privacy` (operator: Wayalabs LLC, `STONE_ESTIMATOR_OPERATOR_NAME`), linked in every page footer. **Edward:** set `STONE_ESTIMATOR_PRIVACY_CONTACT` on Vercel to a monitored mailbox, and have counsel review the text. [docs/privacy-review.md](docs/privacy-review.md) lists what the code handles and the remaining gaps (no erase or export path, no retention rule, duplicate customer rows, subprocessor and log retention to confirm, breach procedure). Intake and AI are left out of the policy until the PII scrub exists.

## Update (Dec 2, 2026): tenant config in Neon

Branch `cursor/tenant-config-neon-23fc` (PR for Edward to merge; not on `main`):

- New tables `tenant_pricebooks` and `tenant_brand_files` (migration `e7a3b9d15c24`), forced RLS, same policy as `supplier_catalogs`. They hold the full price book (cost-plus block included) and `branding.yaml` plus `brand/` files.
- `python -m stone_estimator.import_tenant_config --tenant t001 --data-dir "$STONE_ESTIMATOR_DATA_DIR" [--only all|pricebook|branding] [--dry-run]` validates and loads them. It prints no prices, never changes `confirmed_by_owner`, and never fills the open price lines (marble band, Chevron, tear-out, edge upgrades, backsplash, dishwasher-bracket sell price).
- Estimate, quote, form, and PDF routes read the database first. On Vercel or `STONE_ESTIMATOR_ENVIRONMENT=production` there is no fallback to bundled files, and a database error is surfaced. Good/better/best uses the database book's cost-plus block plus `supplier_catalogs`.
- `data/tenants/t001/pricebook.yaml` in the repo has no cost-plus block. Golden cost-plus tests need `STONE_ESTIMATOR_PRIVATE_DATA_DIR`. The margins remain in git history (private repo).
- Anonymous `/v1/estimate/check` JSON no longer has an `internal_breakdown` key at all.
- ReportLab fonts are registered by content hash, so two tenants with same-named font files cannot get each other's fonts.
- Deploy order: `alembic upgrade head` (owner URL), run the import (app URL), then merge. See [docs/production-plan.md](docs/production-plan.md#tenant-config-import-runbook).

Left alone: supplier YAMLs, the email kit, and the quote template (Phase 3 reference). Still open: the public `GET /estimate?tenant_id=...` band, blocking the `example` tenant in production, catalog DB errors that still fall back to files, `/health/ready`, a key `rotate` command, Neon snapshots.

## Update (Dec 1, 2026)

Neon, checked read-only on Dec 1, 2026 (no URLs, prices, or key material read):

- Alembic is at `d4a91c0e6b18`, the latest revision in the repo.
- Forced row-level security is on `tenants`, `customers`, `quotes`, `api_keys`, and `supplier_catalogs`. The tables are owned by `stone_estimator_owner`, a different role from the app.
- `stone_estimator_app` is not a superuser, has no `BYPASSRLS`, and has no create-role or create-database rights. It has select/insert/update/delete on the data tables and only select/insert on `tenants`.
- Data: tenant `t001`, 1 active API key, 9 supplier catalogs imported Nov 20, 2026 (8 active), 1 quote and 1 customer (probably test data).
- The two owner roles have `BYPASSRLS` (Neon's default for roles it creates). That is fine for migrations. The owner URL must never be set on Vercel.
- History retention is 6 hours on the Free plan and the `production` branch is not protected. The plan asks for daily backups; no snapshot schedule was checked or set.

Not verified (Edward): the Vercel env vars (`STONE_ESTIMATOR_DATABASE_URL` as the app-role URL, `STONE_ESTIMATOR_DEFAULT_TENANT=t001`) and which key was minted.

Security fix (PR #14, `cursor/hide-internal-breakdown-23fc`): anonymous `POST /v1/estimate/check` used to return `internal_breakdown` for cost-plus requests, which exposed the first tenant's slab markup and labor rates. Without `X-API-Key` the route (and the `/estimate` form) now prices at a sell rate only and returns totals only; cost-plus inputs return 403. A key for the same tenant unlocks cost-plus and the build-up. Anonymous calls are rate limited per client address (`STONE_ESTIMATOR_PUBLIC_ESTIMATE_RATE_LIMIT`, default 30 per minute per process). Add an edge rate-limit rule in Vercel as well; see [docs/production-plan.md](docs/production-plan.md#4-deployment).

Still open on the public side: `GET /estimate?tenant_id=...` shows any tenant's sell band and add-on prices, and the `example` demo tenant is not blocked in production.

As of Dec 1, real branding, fonts, and the price book were files, so `t001` PDFs returned 404 on the live site and the repo price book carried the cost-plus block. The Dec 2 update above moves them into Neon.

## Current state (Nov 19, 2026)

Done and on this branch (not merged):

- `/estimate` loads the active price-book sell band and add-on prices. The installed price starts at the low end of the band. Enter is the price action, not a reload.
- Intake is length × depth in inches per piece, plus backsplash height in inches. Exact areas are summed and the total is rounded half up to a whole square foot.
- Header is a solid bar (no blur), does not overflow a 390px screen, and the estimate page links home instead of stacking a second Estimate button.
- `python -m stone_estimator.stone.import_db_catalogs` loads private supplier YAML into `supplier_catalogs` (forced RLS on Postgres). The estimator reads that table when the tenant has rows and otherwise reads the data directory. Tests use synthetic catalogs only.

Still required before the Dec 28, 2026 launch. Edward has to do the items marked **Edward**:

1. **Done in Neon (checked Dec 1, 2026), Edward to confirm on Vercel:** the database, roles, and migrations exist. Confirm `STONE_ESTIMATOR_DATABASE_URL` on Vercel is the `stone_estimator_app` URL and that the owner URL is not set there. SQLite on Vercel does not persist.
2. **Done (checked Dec 1, 2026):** 9 `t001` supplier catalogs are in Neon, 8 active. Re-run the import when a supplier list changes. Good/better/best on the live site still depends on item 1. The price-book sell rate for `t001` already loads from the repo without this step.
3. **Edward:** Optional `STONE_ESTIMATOR_DEFAULT_TENANT=t001`. Until then the form opens on the `example` demo book (test rates, 2.5% card fee). `t001` is in the menu.
4. **Done, rotate as needed:** one active `t001` key exists in Neon. A rotate command is not built yet. Saving and PDF need a key.
5. **Edward:** Confirm `data/tenants/t001/pricebook.yaml` (`confirmed_by_owner` is still false). The larger-job cutoff is set: strictly over 70 sq ft. Marble band, Chevron, tear-out, edge upgrades, and backsplash prices are still missing.
6. Put the real tenant's `branding.yaml`, logo PNG, and TTF files in `STONE_ESTIMATOR_DATA_DIR/tenants/t001/` (and `brand/`). The PDF uses them and falls back to Helvetica when a font file is missing. Stripe payment links are not built. Paste-intake is still a stub. Drawings stay deferred.

Prioritized upgrade plan (after this branch):

| Order | Work | Who |
|---|---|---|
| 1 | Neon database, migrations, catalog import, API key: done. Vercel env check and default tenant | Edward, steps above |
| 2 | Confirm the t001 price book. Larger-job cutoff is set at strictly over 70 sq ft | Edward confirms the book |
| 3 | Stripe card link that charges the displayed card total (cash/Zelle stays the base price) | Code, after the database exists |
| 4 | Drop the real tenant's branding.yaml, logo, and fonts into the private data dir | Edward |
| 5 | Marble band, Chevron, backsplash / edge / tear-out prices | Edward, then data |
| 6 | Paste intake (`parse_intake`) with confirmation before pricing | Code |
| Later | Drawings, slab layout, email, general-contractor trades | After Dec 28 |

Status values: `open`, `claimed`, `in progress`, `blocked`, `ready for review`, `done`.

| WS | Workstream | Branch | Owner (agent) | Status | Issue | Last update (ET) | Notes |
|---|---|---|---|---|---|---|---|
| WS1 | Intake API | `feat/intake` | | open | | | `parse_intake` still a stub |
| WS2 | Pricing and review | `scaffold/fastapi` | 0xwaya Bot | ready for review | | Nov 17, 2026 | Rate + cost-plus pricing, dated price lists, overrides, tax treatment, review flags. 8 past quotes reproduced to the cent; 3 xfail with reasons |
| WS3 | PDF render | `scaffold/fastapi` | 0xwaya Bot | ready for review | | Nov 17, 2026 | ReportLab; branding only from the tenant's branding config at render time; refuses unapproved quotes |
| WS4 | Platform: tenants, persistence, auth, API | `feat/quote-lifecycle` | 0xwaya Bot | ready for review | | Nov 18, 2026 | API keys hashed with sha256 and shown once. Quote save, list, get, approve, and PDF. `/health` and `/v1/estimate/check` stay session-free. Dockerfile still open |
| WS5 | Tests and CI | `feat/ci` | | open | | | Suite green locally (ruff + pytest); CI workflow unchanged |
| WS6 | Postgres tenant isolation | `feat/postgres-rls` | 0xwaya Bot | done | | Nov 17, 2026 | FORCE RLS on tenant-scoped tables, non-owner role `stone_estimator_app`, per-transaction `app.tenant_id`. Postgres tests skip without a server. docker-compose and CI service added |
| WS7 | Supplier sourcing | `feat/supplier-sourcing` | 0xwaya Bot | in progress | | Nov 18, 2026 | Merged supplier lists (every entry kept; same stone at two prices stays two entries). Ballpark good/better/best for preliminary estimates; final uses the measured takeoff and price book. Catalog rows keep the printed name, price, unit, size, and page; `unit_confidence` is printed or inferred. Verification script checks rows against source PDFs. Tests use synthetic fixtures. Parsed costs stay in `STONE_ESTIMATOR_DATA_DIR`. Blanco import is still open. Drawings stay deferred as a later feature. |
| WS8 | Shop pages: book price, inch intake, catalog DB | `cursor/estimate-intake-upgrade-dfdd` | 0xwaya Bot | ready for review | | Nov 19, 2026 | `/` and `/estimate` on FastAPI. Book sell rate and add-on prices load on the form. Dimensions are inches. `import_db_catalogs` loads private YAML into Postgres (`supplier_catalogs`, forced RLS). Estimator reads the DB when that tenant has rows, else the data dir. Header overflow/blur fixed. Synthetic catalog tests only |
| WS9 | Public estimate hardening | `cursor/hide-internal-breakdown-23fc` | Cursor cloud agent | ready for review | #14 | Dec 1, 2026 | Anonymous estimate: rate pricing and totals only, no `internal_breakdown`, per-client rate limit. Keyed requests keep cost-plus. Next: production config guard, preflight command, `/health/ready`, catalog DB errors surfaced in production |
| WS10 | Tenant config in Neon | `cursor/tenant-config-neon-23fc` | Cursor cloud agent | ready for review | | Dec 2, 2026 | `tenant_pricebooks` and `tenant_brand_files` with forced RLS, `import_tenant_config` command, DB-only config in production, repo t001 book without cost-plus, anonymous JSON without `internal_breakdown`, font cache keyed by content |

## Product direction (Edward, Nov 18, 2026)

Two products on one shared engine, not two codebases. The shared core is tenants, price books, deposit terms, tax treatment, PDF render, approval, and API keys.

- **Stone estimator:** first product. Ships first, target launch Mon Dec 28, 2026. Next feature is material sourcing with good/better/best tiers from supplier price books. Drawings and layout input come later.
- **General contractor estimator:** phase 2 after the stone launch. Reuses the shared engine and adds trade modules (tile, demo, framing, plumbing, electrical) and job phases. Stone-only logic stays in its own module so this can be added without a rewrite.

## Done on Nov 18, 2026

- Quote lifecycle API and per-tenant API keys (`feat/quote-lifecycle`): `POST/GET /v1/quotes`, approve, PDF, sha256 keys, Alembic migration with forced RLS on `api_keys`.
- Card fee set to 3% (300 bps) on the first tenant's price book and deposit rules recorded there (10 sq ft or less is lump sum; repeat customers 50/50; new contractors or larger jobs 60/40). Those terms apply to every quote. `customer_relationship` (new/repeat) is on the estimate input. The larger-job cutoff is strictly over 70 sq ft (Edward, Nov 19, 2026). A repeat customer over that cutoff is 60/40.
- Supplier sourcing started on `feat/supplier-sourcing` (local, not pushed): stone module, five slab-list adapters, three-option budgets, tests on synthetic fixtures. Real catalogs live only under the private data directory.
- The November 2025 CitiQuartz price lists stay as the price reference and remain in the budget tiers, labeled only as CitiQuartz, with the possibly-understated caveat and no automatic adjustment.
- Supplier lists are merged, not winner-takes-all. Every active catalog contributes; the same stone from two suppliers stays two entries, linked by a normalized `match_key`, each with its own price. Budget options are ballpark figures (prices subject to change; confirm with the supplier) and cite the exact printed color name, list, and page, plus `also_available_from`. Tier assignment uses each entry's own price. Cost terciles are used on the merged pool so supplier group letters are not mixed.
- Estimates have a `stage`: `preliminary` (default when no drawing or measured takeoff is attached) or `final`. Preliminary leads with the three ballpark budget options and accepts a rough size (`approx_sq_ft` or linear feet + depth). Final uses the measured takeoff and the price book; budget options are optional. Deposit and card-fee rules are the same in both stages.
- Catalog accuracy (Nov 18, 2026): stored color names and codes are exactly as printed; inferred units and sizes are marked (`unit_confidence: printed | inferred`); derived $/sq ft is stored separately with its derivation. `python -m stone_estimator.stone.verify_catalogs` re-extracts each source list and reports per-list match rates, mismatches, and unparsed rows (names and counts only).

## Done on Nov 17, 2026

- Mont porcelain panels, slabs, and tile are excluded from the catalog and budget tiers (Edward, Nov 18, 2026).
- Daltile duplicate codes with different prices keep the highest price (likely the most recent); the other price is stored in an internal note.
- A missing slab size is left blank and is not guessed. Per-sq-ft items without a size stay in the tiers. Per-slab items without a size are flagged `needs_size_from_rep`, listed in `tenants/<id>/needs-size.csv` for the sales rep, and raise `needs_review: slab size unknown, confirm with sales rep` when that stone is cited on an estimate.

- Docs aligned on Python + FastAPI; branding-kit placeholder.
- First tenant's price book imported from Stone Bot's price lists (`data/tenants/t001/pricebook.yaml`, unconfirmed).
- Ohio tax treatment and Q4 2026 county rates (`data/tax/rates.yaml`).
- Postgres row-level security on tenant-scoped tables (`feat/postgres-rls`).

## Waiting on Edward

Confirm the Vercel env (app-role database URL, no owner URL) · `STONE_ESTIMATOR_DEFAULT_TENANT=t001` · edge rate-limit rule in Vercel · decision on where tenant config lives in production · optional Neon snapshot schedule and branch protection · confirm the t001 price book · Chevron category and price · marble band · real tenant logo and font files in the private data dir · county coverage · which of the two November 2025 CitiQuartz sheets is current (the non-copy file is the active import for now) · whether to apply a CitiQuartz price adjustment (left at 0; flagged as possibly understated).

The app host is Vercel (https://stone-estimator.vercel.app, from `main`). The database host is Neon. Exact commands are in [README.md](README.md) and [docs/production-plan.md](docs/production-plan.md#catalog-import-runbook).

## Contract changes

- `price_quote(request, book, tax_table)` replaces `price_quote(request, rates)`.
- `review_quote(quote, book)` replaces `review_quote(quote, rates)`.
- `render_quote_pdf(quote, brand, allow_draft=False)`.
- Quote routes require header `X-API-Key` (`sek.<tenant_id>.<secret>`). The database stores the sha256 of the full key. `GET /health` and `POST /v1/estimate/check` do not.
- `QuoteRequest` gained optional fields: `project_county`, `quote_date`, `pricing_mode`, `rate_cents_per_sq_ft`, `slab_unit_cost_cents`, `supplier_tax_bps`, `custom_items`, `sale_type`, `customer_type`, `property_use`, `business_fixture`, `tax_treatment_override`, `terms_override`.
- `TermsKind` moved to `pipeline/models.py` (still re-exported from `pipeline/terms.py`).
