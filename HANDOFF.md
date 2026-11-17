# HANDOFF: build Stone Estimator to production by Tue Dec 1, 2026

This file is self-contained. A coding agent (Cursor, Copilot, Grok or another bot) should be able to execute it without asking questions. Where a business value is not known yet, this file says exactly what to do instead (make it config and fail closed). Background and product context: [docs/production-plan.md](docs/production-plan.md). Coordination: [STATUS.md](STATUS.md).

## 0. Ground rules for every agent

1. Never push to `main`. Never force-push. Work on your own branch `feat/<module>` (for example `feat/pricing`). Merging into `main` is Edward's call only.
2. Before writing code, claim your workstream in [STATUS.md](STATUS.md) (one commit on your branch that edits only your row) and open or comment on a GitHub issue named `WS<n>: <workstream>`.
3. Only edit files your workstream owns (section 6). If you need a change in a file you don't own, open an issue tagged with the owning workstream and code against the current contract meanwhile. Don't block on other agents.
4. No secrets in the repo. `.env.example` holds names only.
5. No customer branding, names, colors, emails, prices or quote-number prefixes in code, tests or config committed to the repo. Tenant data is loaded at runtime. Client-specific rules are tenant or job overrides (section 4.6).
6. Every PR-ready branch passes `ruff check .`, `ruff format --check .` and `pytest`.
7. Money is integer cents everywhere. Rates are `decimal.Decimal`. Round half up to the cent: `(Decimal(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)` on cent values.

## 1. Goal

A standalone, multi-tenant SaaS that turns a stone countertop job into an approved, branded one-page quote PDF.

- **Materials at launch:** quartz, granite, quartzite, marble, and Chevron (`MaterialCategory.CHEVRON`; category semantics and price band are open, see section 5).
- **Corian rule (core):** a Corian spec is quoted as a Carrara-look quartz equal by default. A per-job override (`QuoteRequest.material_override = True`) quotes the specified material as written. Implemented in `pipeline/materials.py`.
- **Flow:** intake -> pricing -> review -> render (branded PDF), with human approval before render.

## 2. Stack

Matches the scaffold on branch `scaffold/fastapi`.

| Item | Pinned version (pyproject.toml) |
|---|---|
| Python | >= 3.12 (CI runs 3.12 and 3.13) |
| fastapi | 0.163.1 |
| uvicorn[standard] | 0.54.0 |
| pydantic | 2.14.3 |
| pydantic-settings | 2.16.3 |
| dev: pytest | 9.2.0 |
| dev: httpx | 0.28.1 |
| dev: ruff | 0.17.5 |

New dependencies are pinned to an exact version in `pyproject.toml` by the workstream that needs them. Current PyPI versions checked Nov 17, 2026: reportlab 5.1.0 (PDF), sqlalchemy 2.1.9, psycopg 3.3.9 and alembic 1.20.1 (persistence). Use these unless `pip check` reports a conflict.

Setup:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
pytest
uvicorn stone_estimator.main:app --reload
```

## 3. Architecture

```text
POST /v1/intake  ->  pipeline/intake.py   parse_intake()       -> draft QuoteRequest (user confirms)
POST /v1/quotes  ->  pipeline/materials.py resolve_material()  -> Corian rule
                     pipeline/pricing.py   price_quote()       -> Quote (line items, tax, schedule)
                     pipeline/terms.py     select_terms(), payment_schedule()
                     pipeline/review.py    review_quote()      -> ReviewFlag list
POST /v1/quotes/{id}/approve               human approval (required)
GET  /v1/quotes/{id}/pdf -> pipeline/render.py render_quote_pdf(quote, brand: BrandProfile) -> bytes
```

| Stage | Module (real scaffold path) | Status |
|---|---|---|
| Models and contracts | `src/stone_estimator/pipeline/models.py` | Done (extend only by adding optional fields) |
| Material rules | `src/stone_estimator/pipeline/materials.py` | Done, tested |
| Deposit terms | `src/stone_estimator/pipeline/terms.py` | Done, tested |
| Intake | `src/stone_estimator/pipeline/intake.py` | Stub |
| Pricing | `src/stone_estimator/pipeline/pricing.py` | Stub |
| Review | `src/stone_estimator/pipeline/review.py` | Stub |
| Render | `src/stone_estimator/pipeline/render.py` | Stub |
| App and config | `src/stone_estimator/main.py`, `config.py` | Health check only |

Branding: applied only inside `render_quote_pdf` from the tenant's `BrandProfile`. Nothing else reads branding. The default layout is neutral (no logo, neutral colors from `BrandProfile` defaults).

Model use: only `parse_intake` may call an AI model, and only for free text. Scrub emails, phone numbers and street addresses before the call; require strict JSON validated into `QuoteRequest`; on any failure raise `IntakeError` (no defaults). The returned request is a draft until the user confirms it.

## 4. Business rules

### 4.1 Deposit and payment schedule (implemented in `pipeline/terms.py`)

- Default template: 50/50 (`Deposit` 50%, `Balance due after installation` 50%).
- Lump sum (100% on completion of installation) for small jobs; 60/40 (`Deposit to schedule fabrication` 60%, balance 40%) for larger jobs.
- `select_terms(total_cents, small_job_max_cents, large_job_min_cents)`: thresholds come from tenant config and are **TBD** (no built-in values). When a threshold is `None`, that rule is off and 50/50 applies.
- `payment_schedule(total_cents, template)`: each installment except the last is `total * pct / 100` rounded half up; the last (balance) absorbs the remainder so the schedule sums exactly to the total.
- A tenant or job may force a template explicitly (`terms_override`); add that as an optional field when the pricing workstream needs it.

### 4.2 Payment method and card fee

- Cash or Zelle is preferred and is quoted at the base total. No cash discount.
- A card fee applies only when the customer pays through a Stripe payment link with a credit or debit card.
- Rate: tenant setting `card_fee_rate: Decimal | None`. If `None`, the quote shows no card line. If set, the quote shows "Card payment via payment link: +{rate}%" and `card_total_cents = total_cents + round_half_up(total_cents * rate)`. Never hardcode a rate. Card fee is not taxed and is not part of `total_cents`.
- Before enabling a fee for a tenant, the tenant owner confirms card-surcharge rules apply to them (README note, not code).

### 4.3 Sales tax

- Ohio sales tax applies. Implement tax as configuration: tenant setting `tax_rates: dict[str, Decimal]` keyed by two-letter state (later: by jurisdiction code), plus `default_state: str`.
- State used = `QuoteRequest.project_state` or the tenant's `default_state`.
- If the tenant's config has a rate for that state: add a `tax` line = round_half_up(subtotal_cents * rate) on the full subtotal.
- If the state is `OH` and no rate is configured: raise `TaxConfigError` (fail closed; never quote Ohio jobs with zero tax by accident).
- Other states with no configured rate: no tax line, plus a `medium` review flag `tax_not_configured`.
- No percentage appears in code or committed config. Tests use obviously fake rates (for example `Decimal("0.0500")`) labeled as test values.

### 4.4 Materials

- `MaterialCategory`: quartz, granite, quartzite, marble, chevron, other.
- Corian rule: `resolve_material()` runs before pricing. Pricing uses the resolved category and name; the PDF shows the note "Offered as an equal to the specified Corian." when substituted.
- Sealing line only for natural stone (granite, quartzite, marble). Never for quartz. Chevron: no sealing until its category is defined (review flag `chevron_category_unknown`, severity `medium`).

### 4.5 Pricing (to implement)

- Inputs: confirmed `QuoteRequest` + tenant `PriceBook` (material bands, slab prices, add-ons, labor rates, pricing config). Pure function, no I/O.
- Sq ft: each `Piece` = ceil(length_in * depth_in / 144) whole sq ft; `sq_ft_override` replaces the sum when set.
- Range mode: rate per sq ft chosen within the tenant's band for the material. Cost-plus mode: tenant pricing config (markup, per-sq-ft fabrication and install, minimum profit). All values from the price book; missing value -> `PricingConfigError`.
- Add-ons from the price book by code; unknown code -> `PricingConfigError`.
- Order: material/labor lines -> add-ons -> tenant/job overrides (section 4.6) -> subtotal -> tax -> total -> payment schedule -> card total.

### 4.6 Client-specific overrides (not core)

- Free sink promotion (kitchen of at least 50 sq ft, 18-gauge sink only) belongs to the Urban Stone tenant. Model it as a tenant override record (for example `{"code": "free_sink", "kind": "free_item", "addon": "<tenant sink code>", "conditions": {"min_kitchen_sq_ft": 50, "gauge": 18}}`) in that tenant's data, applied by a generic override step. Nothing sink-specific in core code or tests.
- The Corian exception for one customer: use `material_override = True` on that job.
- Generic per-tenant promotions are a 2027 feature; for launch, the override step only needs `free_item` and `amount_off`.

## 5. Open items (do not invent values)

| Item | What to do now |
|---|---|
| Pricing data | Not in the repo. Seed the first tenant's price book from Stone Bot's references: `/workspace/urbanstone/pricing/urban-stone-contractor-price-list.pdf`, `/workspace/urbanstone/pricing/final/Urban-Stone-Contractor-Price-List-2026.pdf`, `/workspace/urbanstone/quotes/template/README.md`. These are on the bot workspace, not in the repo. Import as tenant data outside git (or a private seed loaded at runtime); never as product defaults. Edward confirms the imported numbers. |
| Chevron | Category, brand or product line, and price band unknown. Keep `MaterialCategory.CHEVRON`; pricing a Chevron job without a price-book entry raises `PricingConfigError`. |
| Small/large job threshold | Tenant config, default `None` (50/50 for all jobs) until set. |
| Card fee rate | Tenant config, default `None` (no card line). |
| Tax rate config | Tenant config. Ohio jobs fail closed until a rate is configured. |
| Tear-out, edge upgrades, backsplash prices | Price-book entries; missing -> `PricingConfigError`. |
| Hosting | Build a container image (`Dockerfile`, `uvicorn` on port 8000). Host choice is Edward's. |

## 6. Parallel workstreams

Each workstream owns its paths, works on its branch, and codes against the contracts in `pipeline/models.py`, `pipeline/terms.py` and `pipeline/materials.py`. If a contract must change, add an optional field (backward compatible) and note it in STATUS.md.

| WS | Workstream | Branch | Owns | Contract it provides |
|---|---|---|---|---|
| WS1 | Intake API | `feat/intake` | `pipeline/intake.py`, `src/stone_estimator/api/intake.py`, `src/stone_estimator/privacy.py`, `tests/test_intake*.py`, `tests/test_privacy.py` | `parse_intake(tenant_id, raw) -> QuoteRequest`; `POST /v1/intake`; `IntakeError` |
| WS2 | Pricing and review | `feat/pricing` | `pipeline/pricing.py`, `pipeline/review.py`, `pipeline/pricebook.py`, `pipeline/overrides.py`, `tests/test_pricing*.py`, `tests/test_review.py`, `tests/test_tax.py` | `PriceBook` model; `price_quote(request, pricebook, tenant) -> Quote`; `review_quote(quote, pricebook) -> list[ReviewFlag]`; `PricingConfigError`, `TaxConfigError` |
| WS3 | PDF render | `feat/render` | `pipeline/render.py`, `src/stone_estimator/templates/`, `tests/test_render.py` | `render_quote_pdf(quote, brand) -> bytes`; refuses unapproved quotes (`RenderError`) |
| WS4 | Platform: tenants, persistence, auth, API wiring | `feat/platform` | `config.py`, `main.py`, `src/stone_estimator/tenants.py`, `src/stone_estimator/db/`, `src/stone_estimator/api/quotes.py`, `Dockerfile`, `tests/test_api*.py` | `TenantConfig` (brand, terms thresholds, card_fee_rate, tax_rates, default_state, overrides); API-key auth per tenant (`X-API-Key`); quote storage with frozen snapshot; `POST /v1/quotes`, `POST /v1/quotes/{id}/approve`, `GET /v1/quotes/{id}/pdf` |
| WS5 | Tests and CI | `feat/ci` | `.github/workflows/ci.yml`, `tests/conftest.py`, `tests/fixtures/`, `tests/test_golden.py` | Shared fixtures (fake tenant, fake price book with test values), golden-quote harness that reads a private fixture path from an env var and skips when absent |

Until WS4 lands, other workstreams build `TenantConfig` and `PriceBook` instances directly in tests.

## 7. Tests

Already in the scaffold and passing:

- `tests/test_terms.py`: 50/50 even split; odd-cent total (1001 -> 501 + 500); lump sum; 60/40 (1,000,000 -> 600,000 + 400,000; 12,345 -> 7,407 + 4,938; 1 -> 1 + 0); every template sums exactly to the total for a range of totals; negative total rejected; template percents must total 100; `select_terms` default and both thresholds (inclusive boundaries).
- `tests/test_materials.py`: Corian spec -> Carrara-look quartz with a note; case-insensitive match; override keeps the specified material; non-Corian unchanged; `chevron` is a valid category.
- `tests/test_health.py`, `tests/test_pipeline_stubs.py`.

Required before Dec 1 (each owning workstream):

- WS2: sq ft round-up per piece; range and cost-plus modes with fake price books; unknown add-on and missing Chevron price raise `PricingConfigError`; tax: configured rate adds a line, Ohio without a rate raises `TaxConfigError`, other state without a rate adds a review flag; card total math and `None` rate; sealing never on quartz; override step applies `free_item` only when conditions match, using a fake override.
- WS1: privacy scrub removes emails, phones and street addresses; invalid model JSON raises `IntakeError` (use a fake model); a draft is never priced without confirmation.
- WS3: renders a one-page PDF (check page count) with a fake `BrandProfile`; refuses an unapproved quote; contains no hardcoded brand strings.
- WS4: tenant isolation (tenant A's key can't read tenant B's quotes); approval required before PDF; snapshot unchanged after a price-book edit.
- WS5: CI runs ruff and pytest on 3.12 and 3.13; golden harness reproduces at least 5 real quotes to the cent when the private fixture is present.

## 8. Definition of done: production by Tue Dec 1, 2026 (end of day ET)

- [ ] All five workstreams merged by Edward into `main`; CI green on `main`.
- [ ] `POST /v1/intake`, `POST /v1/quotes`, `POST /v1/quotes/{id}/approve`, `GET /v1/quotes/{id}/pdf` and `GET /health` work end to end against a running instance.
- [ ] The first tenant's price book imported from the sources in section 5 and confirmed by Edward; at least 5 past quotes reproduced to the cent by the golden harness.
- [ ] Deposit, card-fee and tax rules behave as in section 4, with all rates from config and none in code.
- [ ] Corian default and override work; Chevron is accepted, and either priced from the price book or blocked with a clear error.
- [ ] Quotes can't be rendered without approval; every approval is logged.
- [ ] Tenant isolation tested; API keys per tenant; no secrets in the repo.
- [ ] Container image builds and runs; deployment target chosen by Edward; backups on for the database.
- [ ] No customer branding or prices in code (`git grep` check in CI for the first tenant's name and domain).
- [ ] STATUS.md shows every workstream `done`.

If the price book isn't confirmed by Nov 27, report it in STATUS.md and keep building against fake price books; Dec 1 then covers everything except the golden check, which moves to the dogfood phase.
