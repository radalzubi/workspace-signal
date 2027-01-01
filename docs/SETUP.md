# Setup

## Demo

Use the [local demo](../README.md#run-the-dashboard-locally) for a disposable
database with a seeded queue and dry-run publications. The production web image
requires credentials even when the backend uses demo data.

For a fresh Compose installation, set separate `ADMIN_API_KEY` (at least 32
random characters), `DASHBOARD_USER` and `DASHBOARD_PASSWORD` (at least 16
random characters) in a private environment file. Keep all publication and ad
flags off. Run `docker compose up --build`. The public site is at
<http://localhost:3000> and the protected dashboard is at
<http://localhost:3000/overview>. With no dashboard credentials, the homepage
remains available and the dashboard returns HTTP 503.

## Production configuration

Copy `.env.example` to `.env`. Replace database/admin/anonymization secrets first.
Then set the niche, country, price/discount filters, time zone, posting windows,
and budget limits. Configuration validation refuses inverted price/post ranges or
enabled ads without positive hard budgets.

Set `DEMO_MODE=false` only after adding a legal product source. `CSVProductProvider`
and `JSONProductProvider` require the normalized fields documented in
`apps/api/schemas.py`; imports are size-limited and schema validated.

Never paste secret values into the onboarding wizard. Provider secrets belong in
environment variables, a deployment secret store, or the encrypted OAuth flow.

## First live checklist

- Domain and HTTPS are working.
- Database migrations and backups are tested.
- Product feed terms permit the intended use.
- Every asset has affirmative use authorization.
- Affiliate links and disclosures match program rules.
- Pinterest app access, scopes, redirect URI, board, and sandbox behavior pass.
- `DRY_RUN=true`, `AUTO_PUBLISH=false`, and `ENABLE_PAID_ADS=false` remain set.
- At least 20 queue items are manually inspected before changing any safety flag.

