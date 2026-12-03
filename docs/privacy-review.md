# Privacy review (Dec 3, 2026)

Scope: what the repo does with personal data today, what the policy page (`src/stone_estimator/web/templates/privacy.html`, served at `/privacy`) can truthfully say, and what is missing. This is an engineering review, not legal advice. Edward should have the final policy and the tenant terms reviewed by counsel before publishing.

## Starting point

- No privacy policy existed in the repo or its docs, and the web app has no `/privacy` page.
- `HANDOFF.md` and `docs/production-plan.md` plan an intake PII scrub (`src/stone_estimator/privacy.py`). That module does not exist yet, and `parse_intake` is a stub with no intake route. The policy therefore says nothing about AI processing; add it before intake ships.

## What the code handles

| Data | Where | Who sees it |
|---|---|---|
| Customer name, company, email, phone | `customers` table (one new row per saved quote) | The tenant, through its API key |
| Billing address, project name and address, pieces, prices | `quotes.snapshot` JSON (a full copy of the customer is inside it) | The tenant |
| Customer contact details | The quote PDF, including draft PDFs available before approval | The tenant and whoever the shop sends it to |
| API keys | `api_keys`: sha256 and a short prefix only | The tenant's operators |
| Brand-profile details that may identify an individual (legal name, contact email, phone, address) | `tenant_brand_files`; contact details are also rendered in PDFs | The tenant and whoever the shop sends a PDF to |
| Other tenant config (price book, brand assets, supplier catalogs) | `tenant_pricebooks`, `tenant_brand_files`, `supplier_catalogs` | The tenant |
| Anonymous estimate inputs | Not stored. `/v1/estimate/check` and `/estimate` write nothing | Nobody |
| Client IP for rate limiting | In process memory only, a sliding window, never written | Nobody |
| Operational logs | Quote approval log line holds quote id, tenant id and key id. No names, contact details or request bodies | Operators |

Public pages set no cookies, load no third-party scripts, fonts or analytics, and take no accounts. Everything is tenant-isolated with forced row-level security in Postgres (Neon).

Roles: the fabricator ("tenant") decides why and how its customers' data is used, so it is the controller. The service operator is the processor. That needs a data processing clause in the tenant terms.

## Gaps, in priority order

1. **No erase, export or correction path.** There are no delete routes. Removing one person means editing a `customers` row and the copy inside every `quotes.snapshot`, which is frozen by design after approval. Decide what an approved quote keeps (a financial record may need retention) and build an operator command for the rest.
2. **No retention rule.** Customers and quotes are kept forever. Pick a period (and whether unapproved drafts expire sooner) and write it into the policy.
3. **Duplicate customers.** Every saved quote inserts a new `customers` row, so contact details multiply and erasure has more places to reach. Dedupe per tenant before launch volume.
4. **Subprocessors are not listed.** Vercel (hosting, request logs that include IP addresses), Neon (database), GitHub (code, no customer data). Stripe is planned, not built. Confirm each one's data processing terms and the Neon region.
5. **Edge and platform logs.** Vercel keeps request logs with client IPs outside this app. Check the retention setting in the Vercel project (Edward; agents do not change Vercel settings).
6. **Backups.** Neon history is 6 hours on the Free plan and no snapshot schedule is set (see `STATUS.md`). Deleted data would also sit in any backup you add; the policy states a backup window as a placeholder.
7. **Intake and AI.** When intake ships: the scrub must run before any model call, contact fields never go to the model, the model vendor must be listed as a subprocessor, and the provider must not train on the text. Update the policy first.
8. **Breach response.** No incident procedure is written. Add one (who is told, how quickly) to the runbook.
9. **Policy visibility.** Done: `/privacy` is public, linked from every page's footer. Still to do: link it from the tenant terms, and set `STONE_ESTIMATOR_PRIVACY_CONTACT` on Vercel (Edward). Without it the Contact section has no mailbox.
10. **Contact data in quote PDFs.** Draft and approved PDFs carry the customer's contact details; PDFs can also include contact details from the tenant's brand profile. That is the intended output, but tenants should know the file is theirs to protect once downloaded.

## Decisions to confirm (Edward)

The policy states no retention number, backup window or region, because none was decided. The operator is Wayalabs LLC, Cincinnati, Ohio (`STONE_ESTIMATOR_OPERATOR_NAME`), and Ohio law governs. There is no street address yet; add one to the Contact section when there is. Have counsel review the text before launch.
