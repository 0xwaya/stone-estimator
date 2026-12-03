# Privacy Policy

**DRAFT. Not yet reviewed by counsel. Do not publish with open `[[placeholders]]`.**

Effective date: [[date]]

[[Legal entity name]] ("we", "us") runs Stone Estimator, software that stone fabricators ("shops") use to price countertop jobs and issue quotes. This policy explains what personal information the service handles and why. It is written to match what the product does today; see [privacy-review.md](privacy-review.md) for how each statement was checked.

## Two kinds of people

- **Visitors** use the public estimate page without signing in.
- **Shops' customers** are people a shop prices a job for. The shop enters their details.

Shops are separate businesses. For their customers' information the shop decides what is collected and why; we process it on the shop's behalf. If you are a shop's customer and want to see, correct or delete your information, ask the shop first. We will help the shop do it.

## What we handle

**Visitors.** The public estimate takes a material, a size and a project state. We do not ask who you are, do not set cookies, and do not use analytics or advertising trackers. We do not save what you enter. To limit abuse we count requests per network address in memory for about a minute; that count is not written to storage. Our hosting provider keeps its own standard request logs, which include network addresses (see Service providers).

**Shops' customers.** When a shop saves a quote it may enter your name, company, email, phone, billing address, and the project's name and address, along with the job's pieces, materials and prices. A quote stays in the shop's account. When the shop approves it, it can produce a PDF that includes your contact details.

**Shop users.** Shops sign in to the API with a secret key. We store only a one-way hash and a short prefix of each key, never the key itself.

We do not sell personal information, and we do not use it for advertising.

## Why we use it

To price and save quotes, produce approved quote documents, keep each shop's data separate from every other shop's, protect the service from abuse, and fix faults. We do not use customer information to train models.

## Who can see it

Only the shop that entered it, through its own key. Each shop's records are isolated in the database by row-level security, and the application connects with a role that cannot read other shops' rows. Our operators can reach data only as needed to run and secure the service.

## Service providers

We use [[confirm and complete this list]]:

- Vercel, to host the application and serve pages. It keeps request logs with network addresses for [[Vercel log retention]].
- Neon, to host the database in [[database region]].

We will add providers here before they handle personal information, including a payment processor if card payments are added and any AI model provider if free-text intake is added.

## How long we keep it

Quotes and the customer details inside them are kept while the shop's account is active and for [[retention period]] after it ends, unless the shop deletes them earlier or the law requires us to keep a record. Deleted data may remain in backups for up to [[backup window]].

## Your choices and rights

Depending on where you live you may have the right to access, correct, delete or export your information, or object to its use. Contact us at [[privacy contact email]]. If your information is in a shop's account, we will pass the request to the shop or act on its instruction. We will answer within [[response time, e.g. 30 days]].

## Security

Data is encrypted in transit [[confirm: HTTPS on the site and `sslmode=require` on the database URL]]. Access is separated by shop and by key. Keys are stored hashed. No system is perfectly secure; if a breach affects personal information we will notify the affected shops [[without undue delay / within X hours]] so they can meet their own duties.

## Children

The service is for businesses and is not directed to children.

## Changes

We will post changes here and update the effective date. For material changes we will tell shops directly.

## Contact

[[Legal entity name]], [[postal address]], [[privacy contact email]]. Governing law: [[jurisdiction]].
