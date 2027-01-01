# Workspace Signal · DealForge

**Workspace Signal** is a shopping publication. I built **DealForge**, the dashboard behind it, to help an editor decide which deals are worth publishing and see whether they earned more than they cost.

[![DealForge dashboard showing the path from impressions and clicks to purchases, revenue and gross profit](docs/overview.jpg)](docs/overview.jpg)

*Local demo with seeded traffic, purchases and costs. The $11.94 in revenue and $9.96 in gross profit are sample figures.*

## Did the post go out?

An editor clicks Publish and the connection drops. Sending the post again could create a duplicate. The [React queue](apps/web/src/components/Queue.tsx) offers **Check status** and leaves other cards usable. The [worker](apps/api/services/publishing.py#L191-L275) returns an existing receipt when it has one. Before a new post goes out, the worker commits a hold. If it crashes after the provider accepts the post, a restart sees the hold and stops.

[Reproduce a lost response](docs/DELIVERY.md) · [Race two workers](tests/test_publication_delivery.py#L135-L175) · [Interrupt the receipt commit](tests/test_publication_delivery.py#L177-L204) · [Why a $0.15 click turned a profit into a loss](docs/ANALYTICS.md)

[Watch the dashboard walkthrough](https://radalzubi.github.io/radalzubi/previews/?project=workspace) · [See the retry test](tests/test_content.py#L63-L74) · [Inspect profit estimates](apps/api/services/opportunities.py) · [Architecture](docs/ARCHITECTURE.md) · [Rad AlZubi](https://github.com/radalzubi)

I built the FastAPI backend, Next.js interfaces, background jobs and publishing adapters. The system records price history, scores deals, prepares content for an editor, and links clicks and conversions back to each publication. A separate [Case Lantern workflow](docs/CASE_LANTERN_AUTOMATION.md) exports reviewed video drafts.

[![CI](https://github.com/radalzubi/workspace-signal/actions/workflows/ci.yml/badge.svg)](https://github.com/radalzubi/workspace-signal/actions/workflows/ci.yml)

<details>
<summary>See the price card produced by the demo</summary>

<img src="docs/sample-card.png" alt="Sample LED desk lamp shown at $42 with a 40% listed discount and an affiliate disclosure" width="330">

The demo renders a fictional $42 lamp into a 1000 × 1500 PNG. FFmpeg fits the complete card into a vertical clip. If a retry fails halfway through encoding, the [previous video stays available](tests/test_demo_media.py).

</details>

## Run the dashboard locally

Start in a clean checkout without a `.env` file. This example uses Bash, Node.js 24, uv, Python 3.12 and OpenSSL. It creates a temporary SQLite database and a local admin key. The demo uses mock data and keeps external publishing and paid ads off.

```bash
uv venv --python 3.12
uv pip install --python .venv/bin/python -r pyproject.toml
npm ci --ignore-scripts --no-audit --no-fund
(
  set -eu
  demo=$(mktemp -d "$PWD/.venv/demo.XXXXXX")
  export DATABASE_URL="sqlite:///$demo/sample.db" MEDIA_ROOT="$demo/media"
  export ADMIN_API_KEY="$(openssl rand -hex 32)"
  export DEMO_MODE=true DRY_RUN=true AUTO_PUBLISH=false ENABLE_PAID_ADS=false AI_PROVIDER=mock
  export WEB_URL=http://127.0.0.1:3499 ALLOWED_ORIGINS=http://127.0.0.1:3499
  export API_INTERNAL_URL=http://127.0.0.1:8499
  export NEXT_PUBLIC_API_URL="$API_INTERNAL_URL" PUBLIC_API_URL="$API_INTERNAL_URL"
  .venv/bin/python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8499 &
  api=$!
  trap 'kill "$api" 2>/dev/null || true' EXIT
  WATCHPACK_POLLING=9000 node_modules/.bin/next dev apps/web --webpack --hostname 127.0.0.1 --port 3499
)
```

Open the [dashboard](http://127.0.0.1:3499/overview) after the API has finished seeding. The [site root](http://127.0.0.1:3499/) serves the publication. If FFmpeg is installed, the API also renders a vertical video. [The framing test](tests/test_demo_media.py) checks that the entire price card stays visible. If the encoder is unavailable, the demo still creates all four sample publications. Press Ctrl+C in the terminal to stop the demo.

## Development checks

The [release check](scripts/test-release.mjs) starts the production web server twice. The public homepage must load both times. Dashboard routes must return HTTP 503 without access settings and HTTP 401 when a sign-in is required. CI repeats those checks inside the web container and audits the Python and JavaScript dependencies.

The [card renderer](apps/api/services/card.py) uses Skia on the CPU. On Debian or Ubuntu install `libfontconfig1 libgl1 libegl1 libegl-mesa0 fonts-dejavu-core` before local development. The API image includes these packages.

For the full development dependencies, install the Python development extras in the virtual environment.

```bash
uv pip install --python .venv/bin/python -e '.[dev]'
.venv/bin/pytest
.venv/bin/ruff format --check apps workers tests
.venv/bin/ruff check apps workers tests
.venv/bin/mypy apps workers
npm run lint:web
npm run typecheck:web
npm run test:web
npm run build:web
node scripts/test-release.mjs
```

## Architecture at a glance

The web application now serves the public **Workspace Signal** publication at
`/`, including ten launch guides, editorial/legal pages, sitemap, and robots
controls. DealForge operations remain under routes such as `/overview` and are
protected by `DASHBOARD_USER` and `DASHBOARD_PASSWORD` in production.

```mermaid
flowchart LR
  P["Product providers\nMock · CSV · JSON · future APIs"] --> I["Ingestion + price observations"]
  I --> S["Explainable deal scoring"]
  S --> C["AI/mock strategy + templates"]
  C --> Q["Media renderer + quality gates"]
  Q --> A["Human approval queue"]
  A --> X["Pinterest API v5 or dry run"]
  X --> T["Click redirect + conversion import"]
  T --> E["Profit analytics + experiments"]
  E --> S
```

The API owns business rules. External product, AI, TTS, storage, social,
conversion, alert, and paid-promotion capabilities sit behind adapters. The
Next.js dashboard never exposes the admin token: mutations pass through a
server-side proxy. See [Architecture](docs/ARCHITECTURE.md).

## Switch from demo to production

1. Copy `.env.example` to `.env` and rotate `ADMIN_API_KEY`, database password,
   and `ANONYMIZATION_SALT`.
2. Set `DEMO_MODE=false`; import a compliant product CSV/JSON feed or add an
   approved provider adapter.
3. Configure an affiliate program and confirm its link/disclosure rules.
4. Register a Pinterest business app, complete OAuth, choose a board, and test
   against the Pinterest sandbox/trial tier.
5. Keep `DRY_RUN=true` and `AUTO_PUBLISH=false` through at least 20 manual
   reviews. Verify price accuracy, disclosure visibility, and asset rights.
6. Set `DRY_RUN=false` to allow approved manual publication.
7. Only after an additional review period, optionally set `AUTO_PUBLISH=true`.

See [Setup](docs/SETUP.md),
[Pinterest](docs/PINTEREST.md), and
[Deployment](docs/DEPLOYMENT.md).

## Credentials and accounts still required

- An approved Pinterest business developer app: app ID, app secret, OAuth access,
  board ID, and exact redirect URI.
- At least one affiliate program account, tracking ID, product-feed/API access,
  and its exact disclosure and direct-link rules.
- Optional OpenAI API project key. Without it, deterministic content remains
  fully functional.
- Optional S3-compatible bucket and restricted access key.
- A domain and HTTPS certificate before public tracking redirects or OAuth.

## Publishing and advertising safety

To enable Pinterest publishing, `DRY_RUN=false`, valid Pinterest credentials,
a board ID, fresh in-stock product data, an affiliate link, a visible disclosure,
approved content (unless auto-publish is deliberately enabled), and all automated
quality checks must agree.

Paid promotion is an abstraction plus spend import in this MVP. No advertising
API can spend money. Eligibility still requires `ENABLE_PAID_ADS=true`, positive
daily/monthly/per-content hard budgets, winner status, minimum impressions, CTR,
and conversions. See [Paid promotion](docs/PAID_PROMOTION.md).

## Recommended initial niche and 30-day test

Start with **small-space desk setups** as the first content cluster inside the broader
**US home-office and workspace upgrades** niche. It is visual, problem-led,
evergreen, bundle-friendly, and narrower than generic tech deals.

- Days 1–7: 2 Pins/day, manual approval, 20–30 products, no ads. Test
  `problem_solution` versus `under_50` hooks.
- Days 8–14: 3 Pins/day if rejection rate is below 10% and feeds stay fresh.
  Optimize outbound CTR, not engagement alone.
- Days 15–21: retain price bands and categories producing at least one attributed
  conversion; retire repetitive/low-CTR variants.
- Days 22–30: 3–5 Pins/day. Only consider a small paid test for a true winner with
  500+ organic impressions, CTR above 2.5%, and at least one conversion.

Primary success metric: attributable gross profit. First diagnostic metrics:
outbound CTR, earnings per click, conversion rate, and revenue per 1,000 impressions.

## Estimated early monthly software cost

These are planning estimates as of 2026-08-14, excluding advertising, taxes, and
affiliate/provider fees:

| Component | Lean estimate |
|---|---:|
| Shared 2–4 vCPU VPS for web/API/Postgres/Redis/worker | $10–$30 |
| Object storage for early media volume | $0–$5 |
| OpenAI content generation with batching/caching | $5–$35 |
| Domain, backups, monitoring/email allocation | $5–$20 |
| **Expected total** | **$20–$90/month** |

This remains below the requested $50–$150 target at early volume. Actual AI cost
depends on token volume; every call is recorded and hard budgeted. Cloudflare R2
currently includes a free standard-storage allowance and lists standard storage
at $0.015/GB-month with no direct egress charge, but verify before deployment.

## Known MVP limitations

- The included real retailer is intentionally a mock catalog: live product feeds
  require the affiliate/provider access you choose. CSV and JSON imports work now.
- Pinterest image Pin publication is implemented; video generation is supported,
  while live video upload remains export-ready until validated against the
  approved account’s current media-upload access.
- Instagram, TikTok, and YouTube are official-API-ready interfaces with manual
  export packages, not unofficial login bots.
- OAuth refresh metadata is encrypted at rest; automatic refresh rotation should
  be completed after receiving the exact production app grant behavior.
- The application limiter is process-local. Put a CDN/WAF or API gateway rate
  limiter in front of a horizontally scaled deployment.
- The demo uses abstract original product illustrations because no authorized
  retailer media was supplied.

## Repository map

```text
apps/api/                 FastAPI domain and integration adapters
apps/web/                 Next.js admin dashboard
workers/                  Celery tasks and schedule
templates/                Configurable content templates
infrastructure/alembic/   Production migrations
media/generated/          Development media output (ignored)
scripts/                  Backup and restore operations
tests/                    Safety and commercial-logic tests
docs/                     Beginner-friendly operating documentation
```

Commercial intelligence guides:

- [Pinterest SEO](docs/PINTEREST_SEO.md)
- [Affiliate discovery](docs/AFFILIATE_DISCOVERY.md)
- [Product discovery](docs/PRODUCT_DISCOVERY.md)
- [Opportunity scoring](docs/OPPORTUNITY_SCORING.md)
- [SEO experimentation](docs/SEO_EXPERIMENTATION.md)
- [Consolidated SEO and affiliate-profit operating guide](docs/SEO_AFFILIATE_MASTER_GUIDE.md)
- [Affiliate and Pinterest account setup packet](docs/ACCOUNT_SETUP_PACKET.md)

The repository never contains credentials. Run secret scanning before every
release and keep `.env` out of Git.
