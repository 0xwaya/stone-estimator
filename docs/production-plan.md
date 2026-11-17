# Stone Estimator: production plan

Updated Nov 17, 2026 (ET). High-level plan for a standalone estimating and quoting product for stone and countertop contractors. For the build instructions coding agents follow, see [HANDOFF.md](../HANDOFF.md).

Contents: [Product](#product) · [1. MVP scope](#1-mvp-scope) · [2. Stack and architecture](#2-stack-and-architecture) · [3. Data model](#3-data-model) · [4. Deployment](#4-deployment) · [5. Roadmap](#5-roadmap) · [6. Monetization](#6-monetization) · [7. Risks](#7-risks) · [8. Open questions](#8-open-questions) · [Cursor Collaboration Setup](#cursor-collaboration-setup)

## Product

### What it is

A standalone SaaS product: estimating and quoting for stone and countertop contractors. It is not a tool customized to one shop.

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
| Input | Form intake, pieces with sq ft round-up, paste-intake with confirmation | Drawing takeoff assist, photo measurements |
| Pricing | Deterministic pricing from tenant price books, add-ons, deposit templates, card fee, sales tax from config, review flags, human approval | Slab layout and yield, supplier price-list import wizard, generic per-tenant promotions |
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

- **Deposit:** default 50/50 (50% deposit, 50% after installation). Lump sum on small jobs and 60/40 on larger jobs are built-in templates. The small/large thresholds are tenant settings.
- **Payment:** cash or Zelle is the preferred method and is quoted at the base total. There is no cash discount. A card fee applies only when the customer chooses to pay through a Stripe payment link with a credit or debit card. The fee rate is a tenant setting.
- **Sales tax:** Ohio sales tax applies. The rate comes from tenant/jurisdiction configuration; nothing is hardcoded.
- **Sealing:** natural stone only, never quartz.

### Pricing data: to source

Pricing is not in the product yet. The first tenant's price book will be seeded from Stone Bot's existing references (the separate Urban Stone system). These are reference inputs for that tenant, not product defaults, and no numbers are copied into the repo until they're imported as tenant data:

- `/workspace/urbanstone/pricing/urban-stone-contractor-price-list.pdf`
- `/workspace/urbanstone/pricing/final/` (contains `Urban-Stone-Contractor-Price-List-2026.pdf`)
- `/workspace/urbanstone/quotes/template/README.md` (standing pricing rules: cutouts, sealing, payment terms)

### Client-specific overrides (not core)

These belong to the Urban Stone tenant or to a single job, using the same override pattern:

- **Corian exception:** one Urban Stone customer's jobs quote the specified Corian instead of the quartz equal. Handled with the per-job material override.
- **Free sink promotion:** Urban Stone's free stainless sink for kitchens of at least 50 sq ft, 18-gauge only. Stored as that tenant's override; nothing sink-specific is in the core pricing.
- **Branding note:** Urban Stone's quote branding (including the gold chevron mark mentioned in early notes) lives only in its `BrandProfile`.

### Out of scope at launch

Drawing takeoff, slab layout, sending email, collecting payment in-app, and trades other than countertops.

## 2. Stack and architecture

| Layer | Choice |
|---|---|
| Language | Python 3.12+ |
| Web framework | FastAPI, served by uvicorn |
| Models and validation | pydantic v2, pydantic-settings for config |
| Database | Postgres (managed; Supabase is an option) |
| PDF | A Python PDF library chosen in the render workstream |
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
| Launch (v1.0) | Mon Dec 28, 2026 |
| Beta with 5 external contractors | Jan - Feb 2027 |

Prototype exit (Dec 1): the pipeline runs end to end on the first tenant's imported price book, reproduces at least 5 past quotes to the cent, renders a branded one-page PDF, enforces approval, and passes CI. Details are in [HANDOFF.md](../HANDOFF.md).

Honest read: the MVP and the first tenant are realistic for 2026, plus 1-2 founding contractors onboarded by hand. The 5-contractor beta, drawing takeoff and self-serve signup slip to 2027. If the prototype runs late, launch moves to early January rather than cutting tests or the approval step.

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

1. **Chevron:** brand or product line? Which category? What price band?
2. **Small/large job thresholds** for lump sum and 60/40.
3. **Card fee rate** for Stripe payment links.
4. **Sales tax configuration:** rate(s) and jurisdiction rules to load.
5. **Pricing import:** confirm the price lists above are current, and the prices for tear-out, edge upgrades and backsplash.
6. **Hosting** for the FastAPI app.
7. **Product name.**

## Cursor Collaboration Setup

Coding agents work from [HANDOFF.md](../HANDOFF.md) and coordinate in [STATUS.md](../STATUS.md). Edward reviews and merges.

### Starter prompt for Cursor

```text
You're building the Stone Estimator, a multi-tenant SaaS for stone countertop quotes.
Read HANDOFF.md, then docs/production-plan.md. HANDOFF.md is the source of truth for
rules, contracts and the definition of done.

Stack: Python 3.12+, FastAPI, uvicorn, pydantic v2, pydantic-settings. Deps are pinned
in pyproject.toml. Code lives in src/stone_estimator/; tests in tests/ (pytest).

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

Current scaffold (branch `scaffold/fastapi`):

```text
.
├── .github/workflows/ci.yml
├── .env.example
├── .gitignore
├── HANDOFF.md
├── README.md
├── STATUS.md
├── docs/production-plan.md
├── pyproject.toml
├── src/stone_estimator/
│   ├── __init__.py
│   ├── config.py
│   ├── main.py                 # FastAPI app, GET /health
│   └── pipeline/
│       ├── __init__.py
│       ├── models.py           # QuoteRequest, LineItem, Quote, BrandProfile, ...
│       ├── materials.py        # Corian default rule (implemented)
│       ├── terms.py            # deposit templates and installment math (implemented)
│       ├── intake.py           # stub
│       ├── pricing.py          # stub
│       ├── review.py           # stub
│       └── render.py           # stub
└── tests/
    ├── test_health.py
    ├── test_materials.py
    ├── test_pipeline_stubs.py
    └── test_terms.py
```

Planned additions are listed per workstream in [HANDOFF.md](../HANDOFF.md).

### Who writes what

| Bot-authored (reviewed by Edward) | Built by agents in Cursor or Edward |
|---|---|
| This plan, HANDOFF.md, STATUS.md | Intake API and parsing |
| Scaffold, models, terms and materials rules with tests | Pricing engine and review flags |
| Price-book import from the sources in section 1 (as tenant data) | PDF rendering |
| CI workflow | Persistence, auth, Stripe, deployment |

### Keep it lean

Plain functions per pipeline stage, with typed inputs and outputs. No agent framework, graph runtime or multi-agent orchestration inside the app. The guardrails in section 2 are small modules with tests. Add an orchestration layer only if a later feature (drawing takeoff) truly needs multi-step, resumable runs.
