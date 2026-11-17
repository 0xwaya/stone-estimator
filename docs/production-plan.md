# Urban Stone Estimator: production plan

Prepared Nov 17, 2026 (ET) for Edward Mercado. Status: plan only. Nothing here has been built or deployed.

Goal: turn the Urban Stone construction-estimator skill into a standalone web app that produces a priced, branded countertop quote in minutes. Prove it on real Urban Stone jobs first, then sell it to small-to-mid GCs and remodelers in Ohio, Kentucky and Indiana as the stone-and-countertop specialist.

Sources used for this plan:

- The current estimator and quote workflow: the `construction-estimator` and `urban-stone-quote-pdf` skills, the quote toolkit (`quote-template.html`, `make_quote.py`, job-file JSON), the CRM design doc (price-list database and pricing algorithm), the CRM `crm` schema in Supabase, and the 2026 contractor price list. These live in Edward's working files, not in this repo.
- `0xwaya/ceo-agent-system` at `main` (f64f909) for agent patterns. Files cited below exist in that commit.
- `0xwaya/urbanstone` at `main` (a2518da) for the Next.js / Vercel / Supabase conventions.
- Edward's Nov 2026 market research for competitor pricing (section 6).

Internal margin rates (slab markup, labor split, profit floors) are deliberately not reproduced here. The app reads them from a private config table, so docs never need them.

Contents: [Product](#product) · [1. MVP scope](#1-mvp-scope-day-one) · [2. Stack and architecture](#2-stack-and-architecture) · [3. Data model](#3-data-model) · [4. Deployment](#4-deployment) · [5. Roadmap](#5-roadmap) · [6. Monetization](#6-monetization) · [7. Risks](#7-risks) · [8. Open questions](#8-open-questions-for-edward) · [Cursor Collaboration Setup](#cursor-collaboration-setup)

## Product

### What it is

A standalone estimating and quoting product for stone and countertop contractors, sold as a subscription service. It is not a tool customized to Edward or to one shop.

Urban Stone Collective is the first customer and the training ground, not the whole product:

- **Real jobs:** every Urban Stone quote during dogfood runs through the app.
- **Calibration data:** past and new Urban Stone quotes become the golden test set that the pricing engine must reproduce to the cent, and the source for sanity bands and review flags.
- **Quote-format reference:** the current Urban Stone quote is the reference layout for the default template, which other tenants restyle with their own branding.

### What that means for the design

- **Multi-tenant from day one.** Every table carries `org_id` with RLS (section 3), even while Urban Stone is the only org. Adding a second contractor must be data entry, not a code change.
- **Per-tenant price books.** Material bands, slab price lists, add-ons, labor rates, promos and pricing config are rows per org. Urban Stone's numbers are seed data for its own org only.
- **Per-tenant branding.** Logo, colors, fonts, closing block and quote-number prefix live in `orgs.brand` and `orgs.quote_prefix`. The PDF component reads them; it never contains Urban Stone text.
- **Per-tenant terms and deposit rules.** Payment schedules (lump sum, 50/50, 60/40 or anything else), card fee or cash discount, tax defaults and sink promos are per-org templates.
- **No hardcoded Urban Stone values.** No prices, address, email, phone, colors or `USC-Q` prefix in code. A CI check (grep for known Urban Stone strings outside seed files) enforces it.
- **Urban Stone-only integrations stay optional.** The `crm.quotes` sync is an integration switched on for the Urban Stone org, not part of the core flow.

### Target users

| Segment | Who | Why they buy |
|---|---|---|
| Primary | Stone and countertop fabricators and installers (small shops, 1-10 people) | Fast, consistent quotes with slab, cutout, sealing and deposit rules built in |
| Secondary | Small-to-mid GCs and remodelers who sub out or resell countertops | Price the countertop scope of a bid without waiting on a fabricator |
| Later | Kitchen and bath showrooms, cabinet dealers | Quote countertops at the point of sale |

Starting geography: Ohio, Kentucky and Indiana (Greater Cincinnati, Northern Kentucky, southeast Indiana), where Urban Stone already has contractor relationships.

### Pricing model direction (suggestion)

This is a suggested direction, not a decision. It builds on the $49-99 per seat per month range. No new market figures are added here; competitor prices are in section 6.

| Tier | Suggested price | Billing unit | For |
|---|---|---|---|
| Solo | $49 / month | Per company, 1 seat included | Owner-operator shops, range-mode quotes, branded PDF |
| Shop | $99 / month | Per company, includes a small number of seats (to decide), extra seats billed per seat | Fabricators with price books, cost-plus mode, terms templates, promos |
| Extra seat | Within the $49-99 range (to decide) | Per seat | Additional estimators on Shop |

- Per company vs per seat: small shops usually have one estimator, so a per-company base with seats included is simpler to sell than pure per-seat. Pure per-seat stays an option if beta users prefer it.
- Founding-customer offer (suggestion): the first contractors to sign up lock their launch price for 12 months and get a discount during the beta, in exchange for feedback calls and permission to use anonymized quote data for calibration. The discount size is Edward's call.
- AI usage is included up to a per-org monthly cap, so cost per tenant stays predictable.

### What ships at the 2026 launch vs later

| Area | Ships at launch (target Mon Dec 28, 2026) | Later (2027) |
|---|---|---|
| Tenancy | Multi-tenant orgs, RLS, owner and estimator roles | Team permissions beyond owner/estimator, SSO |
| Quote input | Job form, pieces table with sq ft round-up, paste-intake with confirmation | Drawing (plan-sheet) takeoff assist, photo measurements |
| Pricing | Range mode and cost-plus mode, add-ons, promos, terms templates, review flags, human approval | Slab layout and yield, supplier price-list import from PDF |
| Output | Branded one-page quote PDF, quote numbering, frozen pricing snapshot | E-signature, customer portal, quote versions compare view |
| Delivery | Download or copy a signed link; the user sends it | Email sending from the app (Resend), follow-up reminders |
| Billing | Stripe Checkout subscriptions for founding customers | Self-serve plan changes, annual plans, usage add-ons |
| Onboarding | Hands-on onboarding by Edward (price book entered with the customer) | Self-serve signup with price-book import wizard |
| Integrations | Urban Stone CRM sync (Urban Stone org only) | QuickBooks, generic CRM webhooks, other trades (tile) |

## 1. MVP scope (day one)

### What the estimator must do

One flow, used on a phone or laptop: enter a job, get a priced quote PDF in the Urban Stone format, review it, and mark it ready to send. Edward reviews every quote before it goes to a customer. The app never emails a quote on its own in the MVP.

### Inputs

| Group | Fields | Notes |
|---|---|---|
| Customer | name, company, contact person, email, phone, billing address | Contractor or homeowner. Contractor quotes usually carry no tax line. |
| Project | project name, job address (city, state, ZIP), drawing or sheet references, site-visit date | State drives the tax default (OH vs KY vs IN). |
| Material | category (quartz, granite, quartzite, marble), color or product name, thickness (2 cm or 3 cm), supplier, "or equal" text | Quartz never gets sealing. Natural stone does. A Corian spec is quoted as an equal Carrara-look quartz. |
| Area | pieces (area, piece, length x depth in inches), or a total sq ft entered directly | Each piece is rounded up to a whole sq ft. Standard base-cabinet depth defaults to 25.5 in. |
| Specs | edge profile (eased included, upgrades per linear ft), finished ends, cutouts (kitchen sink, vanity sink, cooktop, outlet on full-height splash, faucet holes), backsplash (4 in or full height, sq ft), tear-out and removal of existing tops, on-site cutouts in existing tops, slab count (entered by the estimator) | Unknown items are flagged "tentative" and priced on separate lines. |
| Terms | payment terms template, valid-through date, turnaround, inclusions, exclusions | Defaults come from the org's settings. |

Free-text intake is also allowed: paste an email, a text thread or notes, and the intake step turns it into the fields above for the user to confirm.

### Pricing rules the MVP enforces

- Installed per-sq-ft ranges (Edward's current retail guidance): quartz $55-75, granite $60-85, quartzite $75-110, marble $80-120. The app shows where a quote's effective $/sq ft falls in that range and flags anything outside it.
- Two pricing modes, both deterministic code:
  - Range mode: the user picks a $/sq ft within the band for quick ballparks.
  - Cost-plus mode: Edward's slab-cost formula from the CRM design doc (tax-inclusive slab cost x markup, plus per-sq-ft fabrication and install, plus a minimum-profit floor). Rates come from `pricing_config`, never from code or from the model.
- Add-ons at catalog prices. Current Urban Stone fabrication fees: kitchen sink cutout $200, vanity or small sink $100, cooktop (on site) $250, outlet cutout on a full-height backsplash $75 each, faucet holes no charge, on-site sink cutout in an existing top about $250.
- Sealing only on natural stone. Never on quartz.
- Sink promo: the 18-gauge stainless sink is free during the sale for qualifying jobs, listed at $120 otherwise. The 16-gauge upgrade is $290. Qualification rules are an open question.
- Payment: deposit and balance per a terms template. Edward's brief says 50% deposit, and the 2026 trade price list shows 50% down and 50% after install. The quote toolkit's Nov 11 standing rules say lump sum on small jobs and 60% / 40% on larger ones. The MVP makes this a per-org setting and needs Edward's pick for the default.
- Zelle and cash: the quote shows a cash/Zelle total and a card total. Past quotes did this with a card fee. Whether it's a discount or a card fee, and the rate, are settings.
- Tax: off by default. Added only when the user turns it on, using the rate the user enters. No built-in tax rates.

### Output

- A one-page letter PDF matching the current quote layout: navy header, gold wordmark and gold bar, Manrope and Cormorant Garamond, `USC-Q-####` number, client, project, reference, scope table, line items, totals, inclusions, exclusions, payment terms, gold "Turnaround" note box, closing block with sales@urbanstone.co.
- Gold chevron branding: the current quote template uses the gold bar and wordmark, and the urbanstone site brand kit is blue-accented. The chevron asset needs to be supplied (open question) before the PDF can carry it.
- A saved quote record with a frozen pricing snapshot, so later price changes never alter an issued quote.
- The quote also lands as a row in the CRM (`crm.quotes` and `crm.quote_line_items`) for Urban Stone's own org.

### Out of scope for the MVP

- Automatic takeoff from drawings (the skill does this by hand today with poppler and a scale check). Phase 3.
- Slab layout or nesting. The estimator enters the slab count.
- Sending email or collecting payment. Status only ("draft", "approved", "sent", recorded by hand).
- Other trades (tile, framing).

## 2. Stack and architecture

### Recommended stack

| Layer | Choice | Why |
|---|---|---|
| Web app | Next.js 15 (Pages Router), React 19, Tailwind 3, JavaScript with JSDoc types | Same as `0xwaya/urbanstone/frontend` (`package.json`: next ^15.5.14, react ^19.1.0, tailwindcss 3.4.17). Edward and his tooling already know it. |
| Hosting | Vercel, Node 24 | Matches the urbanstone deployment (`engines.node` 24.x). |
| Database and auth | Supabase Postgres with RLS, Supabase Auth (magic link) | Already used for the urbanstone contractor portal, reviews and CRM. |
| PDF | `@react-pdf/renderer` port of `quote-template.html` | Today's `make_quote.py` needs a local headless Chrome, which doesn't fit serverless. |
| Email (later) | Resend | Already used by urbanstone (`lib/lead-email.js`). |
| Billing (beta) | Stripe Checkout and Billing with a webhook | Same model as ceo-agent-system's `services/billing_service.py` and `services/billing_routes.py`. |
| LLM | One structured-output call per intake, behind a small adapter | Only intake and parsing. Never pricing. |
| Tests | Vitest and Playwright | Same as urbanstone (`vitest.config.mjs`, `playwright.config.mjs`). |

### Architecture

```
Browser (job form / paste-intake)
   |
   v
pages/api/estimates/intake.js  --->  lib/estimator/privacy.js     (scrub before the LLM)
                                     lib/estimator/intake-llm.js  (structured JSON, validated, fail closed)
   |  returns draft fields; the user confirms or edits
   v
pages/api/estimates/price.js   --->  lib/estimator/pricing.js     (pure, deterministic, integer cents)
                                     lib/estimator/review.js      (deterministic sanity flags)
   |
   v
quote draft (Supabase: estimates, estimate_lines, pricing snapshot)
   |
   v  human approval (Edward or the seat owner) -- required before "approved"
pages/api/quotes/[id]/pdf.js   --->  lib/estimator/quote-pdf.jsx  (USC layout)
   |
   v
quotes row (frozen snapshot, USC-Q number)  --->  crm.quotes sync (Urban Stone org only)
```

Rules that keep it safe:

- Pricing is plain deterministic code. `lib/estimator/pricing.js` takes validated inputs plus a rates snapshot and returns line items and totals in integer cents. The same inputs always give the same quote, and it's unit-tested against real past quotes.
- The LLM never sets a number that ends up on a quote. It may suggest sq ft from pasted text, but every suggested field is shown to the user for confirmation, and pricing runs only on confirmed fields.
- A quote can't reach "approved" without a human click, and every approval is logged.

### What to reuse from ceo-agent-system (patterns, not code)

ceo-agent-system is a Python/Flask/LangGraph app with a 16-agent hierarchy. The estimator needs a fraction of that, so it ports a few proven patterns instead of importing the package:

| ceo-agent-system file | Pattern | Estimator use |
|---|---|---|
| `graph_architecture/privacy.py` (`scrub_pii`, `privacy_scrub_node`) | Redact email, phone, address and similar before any LLM call, and keep only detection types on state | `lib/estimator/privacy.js` runs before `intake-llm.js`. Customer contact fields go straight to the database and never to the model. |
| `graph_architecture/llm_nodes.py` (`_call_structured`) | JSON-only model output, schema-validated, raise on failure, never substitute preset output | `intake-llm.js` validates the model's JSON. On failure, the user fills the form by hand. No silent defaults. |
| `graph_architecture/cfo_skepticism.py` (`cfo_skepticism_review`, `route_after_skepticism`) | Deterministic review of structured evidence that raises flags with stable ids, and routes to approval when severity is high | `lib/estimator/review.js`: $/sq ft outside the material band, sealing on quartz, missing cutouts for a listed sink, slab count implausible for the sq ft, quote under the profit floor. High-severity flags block approval until acknowledged. |
| `graph_architecture/approval_nodes.py` (`human_approval_node`, `create_risk_escalation_request`) and `main_graph.py` (`interrupt_before=["approval"]`) | Human-in-the-loop gate; nothing completes while approvals are pending | Quote status machine: `draft -> needs_review -> approved -> sent`. `approved` needs a human action. |
| `services/job_service.py` (`JobStore`: `max_tokens`, `max_cost`, `reserved_*`) and `services/usage_service.py` (`UsageCallback`: explicit output ceiling, fail if model pricing isn't configured) | Per-job token and cost ceilings, reserved before the call | `usage_ledger` table. Each intake call has a token ceiling, and each org has a monthly AI cap. |
| `services/billing_service.py` (`billing_events` dedupe, `billing_audit`) and `services/billing_routes.py` | Idempotent Stripe webhooks, separate sandbox and live stores, audit trail | Seat subscriptions in the beta. Webhook event ids deduped in `billing_events`. |
| `graph_architecture/checkpointer.py` (`create_checkpointer`, Postgres backend) | Durable, resumable multi-step runs | Not needed for the MVP. Use LangGraph.js with a Postgres checkpointer only in phase 3 (drawing takeoff), where a run has many steps and pauses for review. |
| `tools/check_staged_secrets.py`, `.github/workflows/code-quality.yml` | Secret checks before commit and in CI | Mirror urbanstone's `frontend-ci.yml` (gitleaks, lint, test, build). |

## 3. Data model

Supabase Postgres, schema `estimator`. Every tenant table has `org_id` and RLS (`org_id` must match the caller's membership). Money is stored as integer cents. Rates are rows, not code.

```sql
create schema if not exists estimator;

create table estimator.orgs (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  quote_prefix text not null default 'Q',          -- Urban Stone uses 'USC-Q'
  next_quote_number int not null default 1,         -- Urban Stone continues its existing sequence
  brand jsonb not null default '{}',                -- logo url, colors, fonts, closing block
  default_terms_id uuid,
  created_at timestamptz not null default now()
);

create table estimator.memberships (
  org_id uuid references estimator.orgs(id) on delete cascade,
  user_id uuid references auth.users(id) on delete cascade,
  role text not null check (role in ('owner','estimator','viewer')),
  primary key (org_id, user_id)
);

create table estimator.customers (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  kind text not null check (kind in ('contractor','homeowner','other')),
  company_name text, contact_name text, email text, phone text,
  billing_address text, created_at timestamptz not null default now()
);

create table estimator.material_categories (     -- installed $/sq ft guidance bands
  org_id uuid not null references estimator.orgs(id),
  category text not null check (category in ('quartz','granite','quartzite','marble','other')),
  installed_min_cents int not null,              -- quartz 5500, granite 6000, quartzite 7500, marble 8000
  installed_max_cents int not null,              -- quartz 7500, granite 8500, quartzite 11000, marble 12000
  requires_sealing boolean not null,             -- false for quartz
  primary key (org_id, category)
);

create table estimator.suppliers (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  name text not null, website text, phone text, notes text
);

create table estimator.price_lists (
  id uuid primary key default gen_random_uuid(),
  supplier_id uuid not null references estimator.suppliers(id),
  effective_from date not null, effective_to date,
  purchase_tax_rate numeric(6,4),               -- tax the org pays the supplier
  source_file text, notes text
);

create table estimator.materials (               -- slabs
  id uuid primary key default gen_random_uuid(),
  price_list_id uuid not null references estimator.price_lists(id) on delete cascade,
  category text not null,
  name text not null, color_series text,
  thickness text not null check (thickness in ('2cm','3cm')),
  unit text not null check (unit in ('per_slab','per_sq_ft')),
  unit_cost_cents int not null,
  slab_length_in numeric(6,1), slab_width_in numeric(6,1), usable_sq_ft numeric(6,2)
);

create table estimator.addons (                  -- cutouts, edges, splash, removal, sinks, sealing
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  code text not null,                           -- e.g. 'cutout_kitchen_sink'
  label text not null,
  kind text not null check (kind in ('cutout','edge','backsplash','removal','sink','sealing','other')),
  unit text not null check (unit in ('each','per_sq_ft','per_linear_ft','lump')),
  price_cents int not null,
  natural_stone_only boolean not null default false,
  on_site boolean not null default false,
  active boolean not null default true,
  unique (org_id, code)
);

create table estimator.labor_rates (
  org_id uuid not null references estimator.orgs(id),
  code text not null,                           -- e.g. 'fab_install_per_sq_ft', 'installer_per_sq_ft'
  unit text not null check (unit in ('per_sq_ft','per_linear_ft','each','per_hour')),
  rate_cents int not null,
  effective_from date not null default current_date,
  primary key (org_id, code, effective_from)
);

create table estimator.pricing_config (          -- markup, profit floors, card fee, rounding
  org_id uuid not null references estimator.orgs(id),
  key text not null,                            -- 'slab_markup', 'min_profit_cents', 'small_job_max_sq_ft', 'card_fee_pct', 'rounding'
  value numeric(12,4) not null,
  effective_from date not null default current_date,
  note text,
  primary key (org_id, key, effective_from)
);

create table estimator.promos (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  code text not null,                           -- e.g. 'free_18ga_sink'
  kind text not null check (kind in ('free_item','amount_off','percent_off')),
  addon_id uuid references estimator.addons(id),
  value numeric(10,2),
  conditions jsonb not null default '{}',        -- e.g. {"min_sq_ft": ..., "requires_kitchen_sink": true}
  starts_on date, ends_on date
);

create table estimator.terms_templates (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  name text not null,                           -- 'Small job lump sum', '50/50', '60/40'
  schedule jsonb not null,                      -- [{"label":"Deposit to schedule fabrication","pct":50}, ...]
  applies_below_cents int                       -- e.g. lump sum under a threshold
);

create table estimator.estimates (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  customer_id uuid references estimator.customers(id),
  project jsonb not null,                       -- name, address, state, references, visit_date
  material_id uuid references estimator.materials(id),
  category text not null,
  pricing_mode text not null check (pricing_mode in ('range','cost_plus')),
  sq_ft numeric(8,2) not null check (sq_ft > 0),
  slab_count int check (slab_count >= 1),
  pieces jsonb not null default '[]',           -- [{area, piece, length_in, depth_in, sq_ft, tentative}]
  specs jsonb not null default '{}',            -- edges, cutouts, splash, removal
  intake_source text check (intake_source in ('form','paste','email')),
  status text not null default 'draft'
    check (status in ('draft','needs_review','approved','sent','won','lost','superseded')),
  review_flags jsonb not null default '[]',
  created_by uuid references auth.users(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table estimator.estimate_lines (
  id uuid primary key default gen_random_uuid(),
  estimate_id uuid not null references estimator.estimates(id) on delete cascade,
  line_order int not null,
  kind text not null check (kind in ('material','labor','addon','promo','adjustment','tax','fee')),
  description text not null, detail text,
  qty numeric(10,2) not null, unit text not null,
  rate_cents int not null, amount_cents int not null,
  tentative boolean not null default false,
  shown_on_quote boolean not null default true     -- false = internal build line
);

create table estimator.quotes (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  estimate_id uuid not null references estimator.estimates(id),
  quote_number text not null,                     -- 'USC-Q-1055'
  version int not null default 1,
  pricing_snapshot jsonb not null,                -- every rate, price list id, promo and line used
  subtotal_cents int not null, tax_cents int, total_cents int not null,
  cash_total_cents int, card_total_cents int,
  payment_schedule jsonb not null,
  valid_through date,
  pdf_path text,                                  -- Supabase Storage key
  approved_by uuid references auth.users(id), approved_at timestamptz,
  created_at timestamptz not null default now(),
  unique (org_id, quote_number, version)
);

create table estimator.usage_ledger (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references estimator.orgs(id),
  estimate_id uuid references estimator.estimates(id),
  model text not null, input_tokens int not null, output_tokens int not null,
  cost_micros bigint not null, created_at timestamptz not null default now()
);

create table estimator.audit_log (
  id bigserial primary key,
  org_id uuid not null, actor uuid, action text not null,
  subject text not null, detail jsonb, created_at timestamptz not null default now()
);
```

Quote numbers are assigned in one transaction (`update orgs set next_quote_number = next_quote_number + 1 ... returning`) so two estimators can't get the same number.

Types used by the pricing engine (JSDoc in `lib/estimator/types.js`, shown here as TypeScript):

```ts
type Cents = number; // integer

type Category = 'quartz' | 'granite' | 'quartzite' | 'marble' | 'other';

interface PriceInput {
  category: Category;
  mode: 'range' | 'cost_plus';
  sqFt: number;                       // already rounded up per piece
  rangeRateCents?: Cents;             // range mode: chosen $/sq ft
  slab?: { unitCostCents: Cents; unit: 'per_slab' | 'per_sq_ft'; count: number; purchaseTaxRate: number };
  addons: { code: string; qty: number }[];
  promoCodes: string[];
  tax?: { enabled: boolean; rate: number };   // rate entered by the user
  paymentMethod?: 'cash_zelle' | 'card';
}

interface RatesSnapshot {
  bands: Record<Category, { minCents: Cents; maxCents: Cents; requiresSealing: boolean }>;
  addons: Record<string, { label: string; unit: string; priceCents: Cents; naturalStoneOnly: boolean }>;
  labor: Record<string, Cents>;       // e.g. fab_install_per_sq_ft
  config: Record<string, number>;     // slab_markup, min_profit_cents, small_job_max_sq_ft, card_fee_pct, rounding
  promos: { code: string; kind: string; addonCode?: string; value?: number; conditions: Record<string, unknown> }[];
  terms: { label: string; pct: number }[];
}

interface PriceLine {
  kind: 'material' | 'labor' | 'addon' | 'promo' | 'adjustment' | 'tax' | 'fee';
  description: string; qty: number; unit: string;
  rateCents: Cents; amountCents: Cents; tentative?: boolean; shownOnQuote: boolean;
}

interface PriceResult {
  lines: PriceLine[];
  subtotalCents: Cents; taxCents: Cents; totalCents: Cents;
  cashTotalCents?: Cents; cardTotalCents?: Cents;
  effectivePerSqFtCents: Cents;
  schedule: { label: string; amountCents: Cents }[];
  flags: { code: string; severity: 'low' | 'medium' | 'high'; message: string }[];
}

// price(input: PriceInput, rates: RatesSnapshot): PriceResult  -- pure, no I/O
```

## 4. Deployment

- Vercel project for the estimator app (separate from the urbanstone marketing site), Node 24, preview deployments on every branch, production on `main` only.
- Supabase: one new project for the estimator, or a new `estimator` schema in the existing `urbanstone` project for the dogfood phase. For external contractors, a separate project is cleaner because it keeps customer data from other contractors away from Urban Stone's CRM (open question).
- Secrets in Vercel environment variables only (Supabase service role, LLM key, Stripe keys, Resend key). `.env.example` lists names only. The service-role key is used only in API routes, never in the browser.
- Supabase Storage bucket `quotes` (private) for PDFs, served by short-lived signed URLs.
- Rate limits on the intake API through the Vercel firewall, plus the per-org monthly AI cap in `usage_ledger`.
- CI: copy urbanstone's `frontend-ci.yml` (gitleaks secret scan, `npm ci`, lint, test, build).
- Backups: Supabase daily backups. Quotes keep frozen snapshots, so any quote can be re-rendered.

## 5. Roadmap

Target: a production launch in 2026. As of Nov 17, 2026 that leaves about 6 weeks, including Thanksgiving week and the holidays, so the phases are compressed and the 5-contractor beta moves to early 2027.

| Milestone | Dates (ET) | Outcome |
|---|---|---|
| Phase 1: prototype | Wed Nov 18 - Tue Dec 1, 2026 | Working app on a Vercel preview, Urban Stone org seeded |
| Phase 2: internal dogfood | Wed Dec 2 - Fri Dec 18, 2026 | Real Urban Stone quotes issued from the app |
| Code freeze and hardening | Mon Dec 21 - Wed Dec 23, 2026 | Security and RLS review, backups checked, launch checklist |
| **Launch (v1.0)** | **Mon Dec 28, 2026** | Production on Vercel; Urban Stone live, founding-customer signups open (hands-on onboarding) |
| Phase 3: beta with 5 external contractors | Jan - Feb 2027 | 5 OH/KY/IN contractors onboarded and quoting |

Honest read:

- Realistic for 2026: the MVP in section 1, multi-tenant with Urban Stone as the only fully active tenant, and 1-2 founding contractors onboarded by hand if they're lined up during December.
- Has to slip to 2027: the full 5-contractor beta (contractors are hard to onboard over the holidays), drawing takeoff, self-serve signup, email sending from the app, and anything in the "Later" column of the Product section.
- If Phase 1 runs late, launch moves to the first week of January 2027 rather than cutting the golden tests or the approval gate.

### Phase 1: prototype (2 weeks)

| Days | Work |
|---|---|
| Nov 18-19 | Repo scaffold from the urbanstone pattern, Supabase schema and RLS, seed Urban Stone's org (bands, add-ons, terms) |
| Nov 20-24 | `pricing.js` both modes, `review.js` flags, golden tests from at least 5 past Urban Stone quotes (totals must match to the cent) |
| Nov 25-27 | Job form, pieces table with sq ft round-up, live price panel (light days for Thanksgiving) |
| Nov 30 | `quote-pdf.jsx` with per-tenant branding (Urban Stone layout as the default), quote numbering, approval step |
| Dec 1 | Paste-intake with privacy scrub and structured LLM output, magic-link auth, deploy to a Vercel preview |

Exit criteria:

- Re-prices at least 5 past Urban Stone quotes to the cent.
- PDF matches the current layout on one page with no overflow, judged by Edward side by side.
- A second test org with different prices, branding and terms produces a correct quote with no code change.
- No path from LLM output to a price without user confirmation (covered by a test).
- New quote in under 10 minutes from job notes to approved PDF.

### Phase 2: internal dogfood (Dec 2-18, 2026, real Urban Stone jobs)

- Every new Urban Stone quote is made in the app, in parallel with the current workflow for the first week.
- Quotes sync to `crm.quotes` and `crm.quote_line_items`.
- Each issued quote is added to the golden test set (anonymized), so calibration grows with real jobs.
- Track time per quote, edits after the first draft, and flags raised.
- In parallel, Edward lines up founding contractors for January.

Exit criteria:

- Every Urban Stone quote in the window issued from the app (target at least 8), with no pricing error reaching a customer.
- Median time to quote at or under 10 minutes.
- Open questions in section 8 answered, and rates finalized in `pricing_config`.
- Stripe Checkout subscriptions tested end to end in test mode.

### Launch: Mon Dec 28, 2026

Launch checklist:

- Production Vercel deployment from `main`, Supabase production project, backups on.
- RLS tests and the cross-tenant test pass in CI.
- Stripe live mode for founding-customer subscriptions.
- Terms of service and privacy policy published.
- Urban Stone on the production app; `make_quote.py` retired for new quotes.

### Phase 3: beta with 5 external contractors (Jan - Feb 2027)

- Multi-tenant onboarding: import the contractor's price list (CSV, or PDF with confirmation), brand, terms.
- Optional: plan-sheet takeoff assist (upload a PDF, scale check, suggested pieces for the user to confirm). This is where a LangGraph.js graph with a Postgres checkpointer earns its place.

Exit criteria:

- 5 contractors in OH/KY/IN active, each issuing at least 5 quotes.
- At least 3 of 5 say they'd pay at the target price, and at least 2 convert to paid.
- No cross-tenant data access (RLS tests in CI).
- Support load under 1 hour per contractor per week.

## 6. Monetization

### Positioning

Stone-and-countertop quoting that knows slabs, sq ft round-up, cutouts, sealing rules, sink promos and deposit terms out of the box. Generic estimating tools cover every trade. This one produces a stone-shop quote in minutes.

### Market (from Edward's Nov 2026 research)

| Tool | Price (per Edward's research) | Focus |
|---|---|---|
| Clear Estimates | $59-79 / user / month | Remodeling estimates |
| Quotr Lite | $79.90 / month | Trade quoting |
| Kreo Pro | $175 / month | Takeoff |
| Togal | $299 / month | AI takeoff |
| STACK | $299-349 / month | Takeoff and estimating |
| Beam AI | $8K-25K / year | Done-for-you takeoff |

Also from that research: Brasfield & Gorrie uses InEight Estimate and an internal AI platform (Magnus 2.5). Consight targets $50M-$5B GCs. Pelles AI serves MEP and trade contractors. BidSync AI covers all self-perform trades including stone. Boon AI reports 652 estimating hours saved at Guido Construction. None of these is stone- or countertop-specific.

### Pricing

See [Pricing model direction](#pricing-model-direction-suggestion) in the Product section for the suggested tiers and founding-customer offer. The original seat-based outline:

| Plan | Price | For |
|---|---|---|
| Solo | $49 / seat / month | One estimator, range mode, branded PDF, quote history |
| Pro | $99 / seat / month | Cost-plus mode, supplier price lists, promos, terms templates, CRM export, takeoff assist when it ships |

- Below Clear Estimates and Quotr at the entry level, and well under the takeoff tools.
- Annual plans and a beta discount for the first 5 contractors are open questions.
- AI usage capped per org, so the cost per seat is predictable.

### Go to market (OH/KY/IN)

- Start with GCs and remodelers who already buy countertops from Urban Stone. They see the quote format already.
- A free "send me a quote" link that remodelers can use with Urban Stone as the fabricator keeps the app useful even before they pay.
- Local trade groups and supplier showrooms in Greater Cincinnati, Northern Kentucky and southeast Indiana.

## 7. Risks

| Risk | Mitigation |
|---|---|
| A wrong price reaches a customer | Deterministic engine, golden tests from real quotes, review flags, human approval required |
| The LLM invents a measurement | LLM output is only a suggestion. Pricing runs on confirmed fields only. |
| Margin leakage to competitors | Rates live in private `pricing_config` per org. Public docs carry no internal rates. |
| Customer PII in prompts | Privacy scrub before the model. Contact fields never sent to the model. |
| Card surcharge rules | Check card-network and state rules before showing a card fee. Default to a cash/Zelle discount framing. |
| Tax mistakes across OH/KY/IN | Tax off by default, user-entered rate, never a built-in rate |
| Cross-tenant data leak | RLS on every table, RLS tests in CI, service-role key only on the server |
| Conflict of interest: Urban Stone sells to the same GCs it would sell software to | Keep tenants' data isolated and say so in the terms. Decide whether the app carries Urban Stone branding for other tenants. |
| Solo-founder bandwidth | Lean scope, reuse the urbanstone stack, no slab nesting, takeoff only in phase 3 |

## 8. Open questions for Edward

1. Default payment terms: 50% / 50% (your brief and the trade price list) or the Nov 11 rule (lump sum on small jobs, 60% / 40% on larger ones)? And the small-job threshold.
2. Zelle/cash: a discount off the card price, or a card fee on top? What rate?
3. Free sink promo: what makes a job "qualifying" (minimum sq ft, kitchen only, sale dates)?
4. Gold chevron: which file is the chevron mark? The current quote template has the gold bar and wordmark but no chevron.
5. Range mode vs cost-plus: should range mode stay for contractors who don't know slab costs, or should Urban Stone quote only in cost-plus?
6. Tear-out and removal, edge upgrades, backsplash: what are the current prices?
7. The "no quote before an in-person visit" policy: should the app produce "estimate" PDFs before a visit and "quote" PDFs only after?
8. Supabase: a new `estimator` schema in the existing `urbanstone` project for dogfood, or a new project from day one?
9. Brand for other tenants: plain white-label, or "Powered by Urban Stone"?
10. Product name (the repo is `0xwaya/stone-estimator`; the product name is still open).

## Cursor Collaboration Setup

How Edward and the bot split the build: the bot writes the plan, schema and test fixtures, and Edward builds the app live in Cursor. The repo layout follows `0xwaya/urbanstone` at `main` (a2518da): the app lives in `frontend/`, Next.js Pages Router, `.jsx` components, plain `.js` modules in `lib/`, static data in `data/`, Vitest tests in `frontend/tests/*.test.{js,jsx}`, date-prefixed Supabase migrations in `frontend/supabase/migrations/`, Tailwind 3, `vercel.json`, and a path-filtered `.github/workflows/frontend-ci.yml` (gitleaks, `npm ci`, lint, test, build). Code style matches urbanstone: 4-space indent, single quotes, `node:` imports, a lazily created server-only Supabase client like `lib/supabase.js`.

### Starter prompt for Cursor

Paste this into Cursor (Agent mode) in a local clone of `0xwaya/stone-estimator`, where this plan is `docs/production-plan.md`:

```text
You're building the MVP of the Urban Stone Estimator, a countertop quoting app. Read docs/production-plan.md first; it is the source of truth.

Stack and conventions (copy them from my urbanstone repo, frontend/ folder):
- Next.js 15 Pages Router, React 19, Tailwind 3, JavaScript (.js/.jsx) with JSDoc types. No TypeScript, no App Router.
- Node 24. Vitest for unit tests in frontend/tests/*.test.{js,jsx}, Playwright for one smoke test.
- Supabase via @supabase/supabase-js. The server client lives in frontend/lib/supabase.js and is created lazily from SUPABASE_PROJECT_URL and SUPABASE_SERVICE_ROLE_KEY. Never import it into browser code.
- 4-space indent, single quotes.

Hard rules:
1. All pricing lives in frontend/lib/estimator/pricing.js as a pure function price(input, rates) with no I/O. Money is integer cents. Same input, same output.
2. The LLM is only used in frontend/lib/estimator/intake-llm.js to turn pasted notes into draft form fields. Its output is validated, shown to the user to confirm, and never priced directly. If parsing fails, return an error and let the user fill the form; never substitute defaults.
3. Scrub emails, phones and addresses (frontend/lib/estimator/privacy.js) before any text goes to the model.
4. Rates (bands, add-ons, labor, markup, profit floors, card fee, terms) come from Supabase tables, never from constants in code.
5. A quote can't reach status "approved" without a logged human action.
6. Never commit secrets. .env.example lists variable names only.

Start with step 1 only, then stop for my review:
Step 1: scaffold frontend/ (package.json, next.config.mjs, tailwind, vitest config, jsconfig.json, .eslintrc.json) and write frontend/lib/estimator/pricing.js plus frontend/tests/pricing.test.js. Make the tests in frontend/tests/fixtures/golden-quotes.json pass to the cent. Show me the test output.
Next steps (wait for me): review.js flags, the job form, the quote PDF, the API routes, auth, then intake-llm.js.
```

### Proposed file tree (MVP)

Repo: `0xwaya/stone-estimator` (private). Proposed layout:

```text
stone-estimator/
├── .github/
│   └── workflows/
│       └── frontend-ci.yml              # copied from urbanstone: gitleaks, npm ci, lint, test, build
├── .gitignore
├── LICENSE
├── README.md
├── SECURITY.md
├── docs/
│   ├── production-plan.md               # this plan
│   └── PRICING_RULES.md                 # plain-language pricing rules and review flags
└── frontend/
    ├── .env.example                     # names only: SUPABASE_PROJECT_URL, SUPABASE_SERVICE_ROLE_KEY, NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY, LLM_API_KEY, LLM_MODEL, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET
    ├── .eslintrc.json
    ├── .gitignore
    ├── README.md
    ├── jsconfig.json
    ├── middleware.js                    # session check for /app/* and /api/* (not /api/stripe/webhook)
    ├── next.config.mjs
    ├── package.json
    ├── playwright.config.mjs
    ├── postcss.config.js
    ├── tailwind.config.js               # navy + gold quote palette, Manrope + Cormorant Garamond
    ├── vercel.json
    ├── vitest.config.mjs
    ├── vitest.setup.js
    ├── components/
    │   ├── AppShell.jsx
    │   ├── ApprovalBar.jsx              # approve / request changes, shows blocking flags
    │   ├── CustomerFields.jsx
    │   ├── EstimateForm.jsx
    │   ├── LogoMark.jsx
    │   ├── MaterialPicker.jsx
    │   ├── PasteIntake.jsx              # paste notes -> draft fields to confirm
    │   ├── PiecesTable.jsx              # pieces, inches -> sq ft rounded up per piece
    │   ├── PricePanel.jsx               # live totals, $/sq ft vs band, flags
    │   ├── QuoteList.jsx
    │   └── SpecsFields.jsx              # edges, cutouts, backsplash, removal, sink promo
    ├── data/
    │   └── seed-urban-stone.json        # bands, add-ons, terms templates (no internal margin rates)
    ├── lib/
    │   ├── supabase.js                  # server client (same pattern as urbanstone)
    │   ├── supabase-browser.js          # anon client for auth only
    │   ├── auth.js                      # org membership lookup, role checks
    │   ├── quote-number.js              # atomic next USC-Q-#### per org
    │   ├── crm-sync.js                  # Urban Stone org only: write crm.quotes + crm.quote_line_items
    │   ├── usage.js                     # token ceilings and monthly AI cap per org
    │   └── estimator/
    │       ├── types.js                 # JSDoc typedefs: PriceInput, RatesSnapshot, PriceResult
    │       ├── rates.js                 # load a RatesSnapshot for an org from Supabase
    │       ├── pricing.js               # pure deterministic engine, integer cents
    │       ├── review.js                # deterministic flags (band, sealing on quartz, slab count, floor)
    │       ├── privacy.js               # PII scrub before the model
    │       ├── intake-llm.js            # one structured call, validate, fail closed
    │       └── quote-pdf.jsx            # @react-pdf/renderer port of the USC quote layout
    ├── pages/
    │   ├── _app.jsx
    │   ├── _document.jsx
    │   ├── index.jsx                    # landing / sign in
    │   ├── login.jsx
    │   ├── app/
    │   │   ├── index.jsx                # quote list
    │   │   ├── estimates/
    │   │   │   ├── new.jsx
    │   │   │   └── [id].jsx             # edit, price, review, approve
    │   │   └── settings.jsx             # bands, add-ons, terms, branding
    │   └── api/
    │       ├── estimates/
    │       │   ├── index.js             # create / list
    │       │   ├── [id].js              # read / update
    │       │   ├── intake.js            # paste -> draft fields (LLM)
    │       │   └── price.js             # deterministic pricing + flags
    │       ├── quotes/
    │       │   ├── [id]/approve.js
    │       │   └── [id]/pdf.js
    │       └── stripe/
    │           └── webhook.js           # phase 3: idempotent seat billing
    ├── public/
    │   ├── logo.svg
    │   └── fonts/                       # Manrope, Cormorant Garamond
    ├── styles/
    │   └── globals.css
    ├── supabase/
    │   └── migrations/
    │       ├── 20261118_estimator_schema.sql
    │       ├── 20261118b_estimator_rls.sql
    │       └── 20261118c_estimator_seed_urban_stone.sql
    └── tests/
        ├── fixtures/
        │   └── golden-quotes.json       # anonymized past quotes with expected totals
        ├── pricing.test.js
        ├── review.test.js
        ├── privacy.test.js
        ├── intake-llm.test.js           # fake model: bad JSON fails closed, nothing priced
        ├── quote-number.test.js
        ├── rls.test.js                  # cross-org reads must fail
        ├── estimate-form.test.jsx
        └── browser-smoke.spec.mjs
```

### Who writes what

| Bot hands off (written from this plan, reviewed by Edward) | Edward builds live in Cursor |
|---|---|
| `docs/production-plan.md` (this plan) and `docs/PRICING_RULES.md` | Repo scaffold and config: `package.json`, `next.config.mjs`, Tailwind, Vitest, ESLint, `vercel.json` |
| `frontend/supabase/migrations/*.sql` (schema, RLS, Urban Stone seed without internal margin rates) | `lib/estimator/pricing.js` and `review.js`, made green against the fixtures |
| `frontend/data/seed-urban-stone.json` (bands, add-ons, terms templates) | All `components/` and `pages/` (form, price panel, approval, settings) |
| `frontend/tests/fixtures/golden-quotes.json` (anonymized past quotes with expected totals) | `lib/estimator/quote-pdf.jsx` layout tuning against a real quote |
| `frontend/lib/estimator/types.js` (JSDoc typedefs from section 3) | API routes, `middleware.js`, auth and `lib/auth.js` |
| `frontend/.env.example` (names only) and `.github/workflows/frontend-ci.yml` (copied from urbanstone) | `lib/estimator/intake-llm.js`, `privacy.js`, `usage.js`, `crm-sync.js` |
| Test specs for privacy, fail-closed intake and RLS, as failing tests to make pass | Vercel project, Supabase project, environment variables and the private rates in `pricing_config` (entered by Edward directly, never committed) |

The bot never pushes to `main` in the estimator repo. Its hand-off files go on a branch for Edward to merge.

### Keep it lean: when to use ceo-agent-system patterns

- Use the patterns in the section 2 table as plain functions, not as a framework: a privacy scrub, a fail-closed structured call, deterministic review flags, a human approval status, and usage ceilings. Each is a small module and a test.
- Don't bring LangGraph, a checkpointer, or a multi-agent hierarchy into the MVP. The MVP flow is one model call followed by deterministic code and a human click, so a graph adds moving parts without adding safety.
- Add LangGraph.js (with a Postgres checkpointer, as in `graph_architecture/checkpointer.py`) only when a run genuinely has several steps that pause and resume, most likely phase 3 plan-sheet takeoff (render page, check scale, propose pieces, wait for the user, price).
- Don't import Python code from ceo-agent-system. The estimator stays a single JavaScript Next.js app on Vercel, the same shape as urbanstone.
- Keep dependencies to the urbanstone set plus `@react-pdf/renderer` and one LLM SDK. Add others only with a reason in the PR description.
