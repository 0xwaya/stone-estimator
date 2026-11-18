# Stone Estimator: production plan

Updated Nov 18, 2026 (ET). **Stack: Python 3.12+ with FastAPI** (branch `scaffold/fastapi`). A Next.js web app was considered and dropped on Nov 17, 2026; there is no JavaScript app in the plan. High-level plan for a standalone estimating and quoting product. For the build instructions coding agents follow, see [HANDOFF.md](../HANDOFF.md).

Contents: [Product](#product) · [1. MVP scope](#1-mvp-scope) · [Sales tax](#sales-tax) · [Branding kit](#branding-kit-placeholder) · [2. Stack and architecture](#2-stack-and-architecture) · [3. Data model](#3-data-model) · [4. Deployment](#4-deployment) · [5. Roadmap](#5-roadmap) · [6. Monetization](#6-monetization) · [7. Risks](#7-risks) · [8. Open questions](#8-open-questions) · [Cursor Collaboration Setup](#cursor-collaboration-setup)

## Product

### What it is

Two products on one shared estimating engine, not two codebases (Edward, Nov 18, 2026). The shared core is tenants, price books, deposit terms, tax treatment, PDF render, approval, and API keys.

- **Stone estimator:** the first product, and the one this plan ships first. Estimating and quoting for stone and countertop contractors. Urban Stone Collective is the first customer and the training ground, not the whole product. Next feature after the current prototype is material sourcing: merged supplier price books feeding good, better, and best ballpark budget options for preliminary estimates (before a drawing). A final estimate uses a measured takeoff and the price book. Drawings and layout input are deferred until after that.
- **General contractor estimator:** phase 2, after the stone launch. Same engine, plus trade modules (tile, demo, framing, plumbing, electrical) and job phases. Stone-only logic stays in its own module (`src/stone_estimator/stone/`) so this can be added without a rewrite.

It is not a tool customized to one shop.

Urban Stone Collective is the first customer and the training ground, not the whole product:

- **Real jobs:** Urban Stone's quotes run through the app during dogfood.
- **Calibration data:** past and new quotes become the test set the pricing engine must reproduce to the cent.
- **Quote-format reference:** its current quote is a reference for the default layout. Each tenant applies its own branding at PDF output.

### What that means for the design

- **Multi-tenant from day one.** Every record belongs to a tenant. Adding a second contractor is configuration, not code.
- **Per-tenant price books, terms and branding.** Materials, price bands, add-ons, labor rates, deposit templates, card fee, tax jurisdiction and branding are tenant configuration.
- **Branding only at PDF output.** A tenant's `BrandProfile` is passed to the renderer. The codebase carries no customer branding.
- **Client-specific rules are overrides, not core.** A rule one customer uses (for example a promotion or a one-off material choice) is stored as that tenant's or that job's override.

### Target users

| Segment | Who |
|---|---|
| Primary | Stone and countertop fabricators and installers (small shops) |
| Secondary | Small-to-mid GCs and remodelers who price countertop scope |
| Later | Kitchen and bath showrooms, cabinet dealers |

Starting in Ohio, Kentucky and Indiana.

### Pricing model direction (suggestion)

Builds on the $49-99 per seat per month range. A suggestion, not a decision; no new market figures.

| Tier | Suggested price | Billing unit |
|---|---|---|
| Solo | $49 / month | Per company, 1 seat included |
| Shop | $99 / month | Per company, a few seats included (to decide), extra seats billed per seat |

Founding-customer offer (suggestion): early contractors lock their launch price for 12 months with a beta discount, in exchange for feedback and permission to use anonymized quotes for calibration. AI usage is capped per tenant.

### What ships at the 2026 launch vs later

| Area | At launch | Later (2027) |
|---|---|---|
| Tenancy | Multi-tenant, owner and estimator roles | Finer permissions, SSO |
| Input | Form intake, pieces with sq ft round-up, paste-intake with confirmation | Drawing takeoff assist, layout input, photo measurements (deferred) |
| Pricing | Deterministic pricing from tenant price books, add-ons, deposit templates, card fee, tax treatment and rates from data, review flags, human approval; first slice of supplier sourcing (good/better/best budget options) | Slab layout and yield, more supplier feeds, generic per-tenant promotions |
| Output | Branded one-page quote PDF, quote numbering, frozen pricing snapshot | E-signature, customer portal |
| Delivery | Download or share link; the user sends it | Email from the app, follow-ups |
| Billing | Stripe subscriptions for founding customers | Self-serve plans, annual billing |

## 1. MVP scope

### Materials at launch

Stone countertops only: **quartz, granite, quartzite, marble, and Chevron.** Chevron's category and price band are not defined yet (open question).

**Corian rule (core):** a Corian spec is quoted as a Carrara-look quartz equal by default. A per-job override quotes the specified material as written.

### Flow

intake -> pricing -> review -> branded PDF

1. **Intake:** customer, project, material and thickness, pieces (inches, rounded up to whole sq ft per piece), specs (edges, cutouts, backsplash, removal), slab count. Free text can be parsed into a draft that the user confirms.
2. **Pricing:** deterministic code on confirmed inputs and the tenant's price book. Integer cents.
3. **Review:** rule-based flags (price outside the material's band, missing items, implausible slab count). A person approves every quote.
4. **Render:** one-page quote PDF with the tenant's `BrandProfile`, quote number and a frozen pricing snapshot.

### Business rules

- **Deposit:** these terms apply to every quote (Edward, Nov 18, 2026): **lump sum on completion for jobs of 10 sq ft or less**; **50/50 for a repeat customer**; **60/40 for a new contractor or a larger job**. The large-job cutoff is still unset (`large_job_min_sq_ft` / `large_job_min_cents` stay null); the engine then raises `needs_review: large-job cutoff unset` when that cutoff could change the split. New vs repeat is `QuoteRequest.customer_relationship`; `customer_type` is the contractor flag (and is also used for tax).
- **Payment:** cash or Zelle is the preferred method and is quoted at the base price. There is no cash discount. A card fee applies only when the customer pays through a Stripe payment link with a card. The fee rate is a tenant setting. Visa caps credit-card surcharges at 3% and debit cards can't be surcharged; the engine flags any rate above 3%. First tenant: 3%, set Nov 18, 2026.
- **Sales tax:** see [Sales tax](#sales-tax). Rates come from data; nothing is hardcoded.
- **Sealing:** natural stone only, never quartz.
- **Scope of the service:** design, raw materials, fabrication and installation are sold as one installed service.

### Pricing data

Pricing is sourced from Stone Bot's price lists. The first tenant's price book was imported on Nov 17, 2026 into tenant data (`data/tenants/t001/pricebook.yaml`), not product defaults, and still needs Edward's confirmation. Sources:

- `/workspace/urbanstone/pricing/urban-stone-contractor-price-list.pdf`
- `/workspace/urbanstone/pricing/final/` (contains `Urban-Stone-Contractor-Price-List-2026.pdf`)
- `/workspace/urbanstone/quotes/template/README.md` (standing pricing rules: cutouts, sealing, payment terms)
- `/workspace/urbanstone/quotes/quote-log.md` (add-on prices on past quotes; past quotes are the regression set)

Imported: price bands for granite, quartz and quartzite (3cm), sink and add-on prices, cost-plus settings, deposit thresholds, card fee (3%). Gaps: marble band, Chevron category and price, tear-out, edge upgrades and backsplash prices, large-job threshold.

Supplier cost catalogs (what the shop pays) are a separate feed from the contractor price book. They live only under `STONE_ESTIMATOR_DATA_DIR`, never in the repo, and are the source for good/better/best ballpark budget options. Every catalog row keeps the supplier's printed name, code, price, unit, slab size, list, and page; inferred units are marked. The same stone from two suppliers is kept as two entries. A verification script re-extracts each source PDF and reports match rates by name, not costs.

### Client-specific overrides (not core)

These belong to the Urban Stone tenant or to a single job, using the same override pattern:

- **Corian exception:** the Nov 12 Corian bid (via Hallmark) was a one-customer exception, not a rule. Handled with the per-job material override.
- **Free sink promotion:** Urban Stone's free stainless sink for kitchens of at least 50 sq ft, 18-gauge only. Stored as that tenant's override; nothing sink-specific is in the core pricing.
- **Branding note:** each tenant's quote branding lives only in its own branding config, outside the codebase, and is applied when the PDF is rendered.

### Out of scope at launch

Drawing takeoff and layout input (deferred), slab layout, sending email, collecting payment in-app, and the general contractor product (phase 2: tile, demo, framing, plumbing, electrical, and job phases).

## Sales tax

> **CPA must confirm before tax logic ships. This is not tax or legal advice.** The same flag is in `src/stone_estimator/pipeline/tax.py`, and every quote and check response carries it until a CPA signs off.

Ohio rules as researched on Nov 17, 2026:

| Sale | Treatment | Quote shows |
|---|---|---|
| Design + raw materials + fabrication + installation sold as one installed service (residential or contractor-managed) | Construction contract (ORC 5739.01(B)(5), OAC 5703-9-14). The contractor pays tax on the materials it buys. Bundling design and fabrication doesn't change this. | No sales-tax line |
| Material-only or fabrication-only sale to a homeowner | Retail sale, taxable | Tax line at the county rate |
| Counters installed as business fixtures (e.g. commercial bars and counters) | Taxable | Tax line at the county rate |
| Material- or fabrication-only sale to a contractor or business | Needs review (exemption certificates, dual-role election) | No tax line until a person decides |
| Jobs outside Ohio | Needs review (only Ohio researched) | No tax line until a person decides |

- **Dual-role election:** a fabricator that both sells at retail and installs under construction contracts must elect how slab purchases are taxed (OAC 5703-9-14(F)).
- **Deposit cap:** ORC 4722 limits deposits on residential contracts over $25,000 to 10%, or up to 75% of special-order items. The engine raises a high-severity flag when a schedule exceeds it.
- **Right to cancel:** ORC 1345.22 gives a 3-day right to cancel for contracts signed at the customer's home. The engine adds a reminder on Ohio residential jobs.
- **Rates (Q4 2026, no change announced for Jan 1, 2027):** Ohio state 5.75%; combined Hamilton 7.80%, Butler 6.50%, Clermont 6.75%, Warren 7.25%, Montgomery 7.50%. Kentucky 6%, Indiana 7%. Stored in `data/tax/rates.yaml`.
- **Past quotes:** one past Ohio residential installed quote showed a 7.8% tax line. Under the construction-contract rule it would show none; the regression test reproduces it only with a per-job tax override, which raises a review flag. Ask the CPA.

## Branding kit (placeholder)

A product branding kit (logo, colors, typography, chevron mark placement) is planned but **not located yet**. Its slots are in `data/branding/kit-placeholder.yaml`, all empty. The kit stays fully separate from any tenant's brand: tenants' branding lives in their own branding config outside the repo and is applied only at PDF render time.

## 2. Stack and architecture

| Layer | Choice |
|---|---|
| Language | Python 3.12+ |
| Web framework | FastAPI, served by uvicorn |
| Models and validation | pydantic v2, pydantic-settings for config |
| Database | SQLAlchemy 2 + Alembic; SQLite for local/dev, Postgres in production (Supabase is an option; row-level security is a next step) |
| PDF | ReportLab 5.1.0 (pure Python, no system libraries) |
| Config data | YAML per tenant (price book, branding) and a shared tax-rate table |
| Payments | Stripe (subscriptions; payment links for customer card payments) |
| Tests and lint | pytest, httpx, ruff; CI on GitHub Actions |

Dependencies are pinned in `pyproject.toml`. The code is laid out as `src/stone_estimator/` with a `pipeline/` package holding one module per stage (see [Cursor Collaboration Setup](#cursor-collaboration-setup)).

Guardrails:

- **Deterministic pricing.** The AI model never sets a price. It may only turn free text into a draft that the user confirms.
- **PII scrub** before any text is sent to a model; contact fields never go to the model.
- **Strict structured output** from the model, validated against a schema; on failure the request fails and the user fills the form. No silent defaults.
- **Human approval** before a quote is final or rendered.
- **Usage caps** on model calls per tenant.

## 3. Data model

Summary (Postgres, every table keyed by tenant, money in integer cents, rates as data):

- **Tenants and users:** tenants, memberships and roles, `BrandProfile`, quote-number prefix and sequence.
- **Price book:** material categories and price bands, suppliers and price lists, materials (slabs), add-ons (cutouts, edges, backsplash, removal, sealing), labor rates, pricing config.
- **Terms and payment:** deposit templates, small/large thresholds, card fee rate, tax jurisdictions and rates.
- **Overrides:** tenant-level and job-level overrides (promotions, material exceptions).
- **Work:** customers, quote requests, line items, quotes with a frozen pricing snapshot, approvals, audit log, model usage.

## 4. Deployment

- FastAPI app in a container or a Python serverless runtime. Hosting choice is an open question.
- Managed Postgres with daily backups; private storage for PDFs.
- Secrets in the host's environment settings only. `.env.example` holds names, never values.
- CI runs ruff and pytest on every pull request.

## 5. Roadmap

| Milestone | Dates (ET) |
|---|---|
| Prototype | Wed Nov 18 - Tue Dec 1, 2026 |
| Internal dogfood on real Urban Stone jobs | Wed Dec 2 - Fri Dec 18, 2026 |
| Code freeze and hardening | Mon Dec 21 - Wed Dec 23, 2026 |
| Launch (v1.0), stone product | Mon Dec 28, 2026 |
| Beta with 5 external contractors | Jan - Feb 2027 |
| General contractor product (phase 2) | After the stone launch, 2027 |

Prototype exit (Dec 1): the pipeline runs end to end on the first tenant's imported price book, reproduces at least 5 past quotes to the cent, renders a branded one-page PDF, enforces approval, and passes CI. Details are in [HANDOFF.md](../HANDOFF.md).

Honest read: the stone MVP and the first tenant are realistic for 2026, plus 1-2 founding contractors onboarded by hand. The 5-contractor beta, drawing takeoff, the general contractor product, and self-serve signup slip to 2027. If the prototype runs late, launch moves to early January rather than cutting tests or the approval step.

## 6. Monetization

Positioning: the stone-and-countertop specialist, against generic estimating tools.

Competitor prices from Edward's Nov 2026 research:

| Tool | Price |
|---|---|
| Clear Estimates | $59-79 / user / month |
| Quotr Lite | $79.90 / month |
| Kreo Pro | $175 / month |
| Togal | $299 / month |
| STACK | $299-349 / month |
| Beam AI | $8K-25K / year (done for you) |

None of these is stone- or countertop-specific. Suggested tiers are in the [Product](#product) section.

## 7. Risks

| Risk | Mitigation |
|---|---|
| A wrong price reaches a customer | Deterministic engine, golden tests, review flags, human approval |
| Pricing not sourced in time | Import the first tenant's price book in week 1; block launch until it's confirmed |
| The model invents a measurement | Model output is a draft only; pricing runs on confirmed fields |
| Tax or card-fee errors | Rates from config only; check card-surcharge rules before enabling the fee |
| Client rules leak into the core | Overrides are tenant or job data, never code |
| Cross-tenant data leak | Tenant scoping on every query, tests for it in CI |

## 8. Open questions

1. **Chevron:** which category, and what price? Is "Chevron" also a branding mark (kit placement slot)?
2. **Large-job threshold** for 60/40 (sq ft or dollars). Small jobs are settled: 10 sq ft or less is lump sum. Until it is set, quotes that could go either way carry `needs_review: large-job cutoff unset`.
3. **Card fee rate** for other tenants (Urban Stone is 3%, credit only, Visa cap).
4. **CPA review** of the tax treatment, the dual-role election and the past quote that showed a tax line.
5. **Ohio county rate config:** confirm the counties to support and who updates rates each quarter.
6. **Pricing import:** confirm the imported price book; add the marble band and tear-out, edge-upgrade and backsplash prices.
7. **Branding kit:** where it is.
8. **Hosting / deploy target** for the FastAPI app, and Postgres row-level security.
9. **Product name.**
10. **Large-job cutoff** so 60/40 can be applied automatically on larger jobs. The new-vs-repeat field (`customer_relationship`) is in place.
11. **Supplier lists:** confirm the unit on each book when the page does not print one; add further suppliers as files arrive.

## Cursor Collaboration Setup

Coding agents work from [HANDOFF.md](../HANDOFF.md) and coordinate in [STATUS.md](../STATUS.md). Edward reviews and merges.

### Starter prompt for Cursor

```text
You're building the Stone Estimator, a multi-tenant SaaS for stone countertop quotes.
Read HANDOFF.md, then docs/production-plan.md. HANDOFF.md is the source of truth for
rules, contracts and the definition of done.

Stack: Python 3.12+, FastAPI, uvicorn, pydantic v2, SQLAlchemy 2 + Alembic, ReportLab.
Deps are pinned in pyproject.toml. Code lives in src/stone_estimator/; tests in tests/ (pytest).

Hard rules:
1. Pricing is deterministic code with integer cents. The model never sets a price.
2. Branding comes only from a BrandProfile passed at render time. No customer branding in code.
3. Rates, thresholds, card fee and tax come from config, never hardcoded.
4. Client-specific rules are tenant or job overrides, not core.
5. Never push to main. Work on feat/<module>, claim it in STATUS.md first.

Start: pick an unclaimed workstream in STATUS.md, claim it, set up the venv
(pip install -e '.[dev]'), run pytest, then implement against the pydantic models in
src/stone_estimator/pipeline/models.py. Keep ruff and pytest green.
```

### File tree

Current tree (branch `scaffold/fastapi`):

```text
.
├── .github/workflows/ci.yml
├── alembic.ini, migrations/        # Alembic migrations (initial: tenants, customers, quotes)
├── data/
│   ├── branding/kit-placeholder.yaml   # empty branding-kit slots
│   ├── tax/rates.yaml                  # state and county rates (CPA to confirm)
│   └── tenants/<id>/pricebook.yaml     # per-tenant price books (example = test values)
├── HANDOFF.md, README.md, STATUS.md, docs/production-plan.md
├── pyproject.toml
├── src/stone_estimator/
│   ├── main.py                 # FastAPI app: GET /health, POST /v1/estimate/check
│   ├── config.py               # STONE_ESTIMATOR_* settings (data dir, database URL)
│   ├── api/estimate.py         # check endpoint
│   ├── db/                     # SQLAlchemy models, session, tenant-scoped repository
│   └── pipeline/
│       ├── models.py           # QuoteRequest, LineItem, Quote, BrandProfile, enums
│       ├── materials.py        # Corian default rule
│       ├── terms.py            # deposit templates and installment math
│       ├── pricebook.py        # PriceBook model and loader
│       ├── pricing.py          # rate and cost-plus pricing, integer cents
│       ├── tax.py              # tax treatment and rates (CPA must confirm)
│       ├── review.py           # review flags
│       ├── render.py           # quote PDF, branding at render time only
│       └── intake.py           # stub
│   └── stone/                  # stone-only product module (WS7, feat/supplier-sourcing)
└── tests/                      # pricing, golden past quotes, tax, render, db, api, guards
```

Planned additions are listed per workstream in [HANDOFF.md](../HANDOFF.md).

### Who writes what

| Bot-authored (reviewed by Edward) | Built by agents in Cursor or Edward |
|---|---|
| This plan, HANDOFF.md, STATUS.md | Intake API and parsing |
| Scaffold, models, terms and materials rules, pricing, tax, render, DB and check endpoint (prototype) | Hardening of pricing and review flags |
| Price-book import from the sources in section 1 (as tenant data) | PDF rendering |
| CI workflow | Persistence, auth, Stripe, deployment |

### Keep it lean

Plain functions per pipeline stage, with typed inputs and outputs. No agent framework, graph runtime or multi-agent orchestration inside the app. The guardrails in section 2 are small modules with tests. Add an orchestration layer only if a later feature (drawing takeoff) truly needs multi-step, resumable runs.
