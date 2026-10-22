# Lantern

Personal research workbench for US, China A-share and Hong Kong markets: live wire, Need to know,
AI reads, index and company views, industry research, post-market reports. Every value on screen
comes from a live source and names it; when no source answers, the UI shows an empty state.

**Personal use only.** Most market data comes from site front-end APIs (Tencent, Sina, Eastmoney,
Yahoo, THS, CLS) via Vibe-Research's data layer. Those are licensed for private research, not
redistribution, so billing and accounts are deliberately absent.

## Run

```sh
cp .env.example .env    # then fill in keys (see below)
./run.sh                # builds the frontend, serves everything on http://localhost:8910
./run.sh dev            # backend :8910 + Vite dev server with hot reload on http://localhost:5899
```

If your shell exports `HTTP_PROXY`, open the app in a browser that bypasses the proxy for localhost
(`curl --noproxy '*'` for API calls).

## Keys (`.env`)

| Key | Used for | Without it |
| --- | --- | --- |
| `DATABASE_URL` (or `POSTGRES_URL`) | Supabase Postgres connection string, backend only | Local SQLite; Vercel requires a Postgres URL |
| `GLM_API_KEY` (+ `GLM_BASE_URL`, `GLM_MODEL`) | Impact scores, translations, AI reads, post-market analysis, industry packs, macro calendar, peers | Raw wire only; AI panels say AI is off |
| `GLM_DEEP_EFFORT` (`low` default, `high`, `max`) | Reasoning effort for deep reads; `low` ≈ 20 s per read, default effort took ~4 min | — |
| `GLM_SEARCH_ENGINE` (`search_pro_quark` default) | Zhipu web-search engine for calendars, industry packs, peers | — |
| `FINNHUB_KEY` | US market news, company news, profiles, peers, fallbacks | Those fallbacks are skipped |
| `TUSHARE_TOKEN` | Trading calendars (holidays), CN fundamentals and holders fallbacks | Sessions assume weekdays (flagged "unverified") |
| `SEC_CONTACT` (`Name email`) | SEC EDGAR 8-K filing stream (SEC requires a declared User-Agent) | EDGAR poller stays off |

## Supabase database

Use Supabase **Postgres** for deployed data. `DATABASE_URL` takes precedence over
`POSTGRES_URL`; without either, local development uses `LANTERN_DB`. Vercel fails
startup when neither URL is configured, rather than writing to ephemeral SQLite.

1. In the intended Supabase project, open **Connect → Transaction pooler** and
   save its Postgres connection string as `DATABASE_URL` in the root `.env` and
   the backend's deployment environment. URL-encode special characters in the
   database password. Keep the URL server-side; a Supabase project URL or
   publishable/anon key is not a database connection string.
2. Install `backend/requirements.txt` in your Python environment. From `backend/`,
   run `python -m app.store.migrate` once before starting the backend. This creates
   Lantern's eight tables and indexes in the dedicated `lantern` schema, leaving
   other applications' schemas alone. Rerunning it is safe. Runtime startup only
   checks that the schema exists; it does not run DDL.
3. Start the application normally. Connections use TLS by default, a small local
   pool, and disabled prepared statements for compatibility with Supabase's
   transaction pooler. Each query sets the schema within its own transaction;
   it does not rely on session settings surviving between pooled requests.

Tables have RLS enabled without browser-facing policies. Access goes through the
FastAPI backend. For a restricted runtime account, apply
`backend/app/store/migrations/20261022082031_lantern_backend_role.sql` once using
an administrator after creating the schema. Then provision its LOGIN password
separately and configure the backend URL with the pooler username
`lantern_backend.<project-ref>`. Passwords are never stored in migration files.
This role has SELECT, INSERT and UPDATE on Lantern's eight tables, with policies
limited to that role; it cannot create schema objects or delete rows. Use an
administrator connection for schema migrations, rather than this runtime URL.
Do not expose the `lantern` schema through the Supabase Data API or put the
database URL in frontend code.

To import an existing local database, stop the old backend first, keep the SQLite
file as a backup, and run from `backend/`:

```sh
python -m app.store.migrate --sqlite /absolute/path/to/lantern.db
```

The importer reads SQLite without modifying it and copies all available Lantern
tables in one Postgres transaction. It verifies every source row against the
destination. Existing identical rows are safe to re-import; differing rows cause
the entire data import to roll back instead of overwriting destination data.
The command reports row counts, never credentials. Historical SQLite schemas
without the `industries` column use the destination's default for that column.

## Vercel deployment

The root `vercel.json` deploys the Vite frontend and FastAPI backend together
using Vercel Services (Beta). Routes under `/api/` go to the backend; other
routes go to the SPA. Use Python 3.12 and the Seoul (`icn1`) function region.

Set production-only `DATABASE_URL` and `CRON_SECRET` as sensitive Vercel environment
variables, plus `LANTERN_NO_POLLERS=1`. Copy any configured provider credentials
server-side as well. Preview environments need a separate database before use.
Keep Vercel Authentication enabled because this personal application has no
per-user authorization for watchlist writes or research generation.

Supabase Cron calls `POST /api/internal/poll?job=<name>` with
`Authorization: Bearer <CRON_SECRET>` every minute. Job names are `quotes`, `cls`,
`em_global`, `finnhub_news`, `cninfo`, `company_news`, `edgar`, `rss`, `enrich`,
`calendar`, `postmarket`, and `research`. Each call runs at most one due job and waits for
completion. Atomic leases in `lantern.kv` prevent duplicate concurrent runs,
survive function restarts, expire after 330 seconds, and enforce source intervals
with a minimum of 60 seconds. Do not raise the 300-second function limit without
also increasing the lease lifetime. The local backend retains its continuous loops.

Enable `pg_cron` and `pg_net` with the migration beside the other database
migrations. The migration installs the schedules paused; activate them only after
the endpoint works. Store `lantern_cron_url`, `lantern_cron_secret` and
`lantern_vercel_bypass` in Supabase Vault. The last secret is a Vercel automation
bypass scoped to this project, sent in `x-vercel-protection-bypass`, so scheduled
calls can pass Vercel Authentication. Never commit these values.

Cloud snapshots refresh over HTTP every minute (research lists every five
minutes), as WebSocket broadcasts and replay buffers are local to one instance.
Socket reconnects request a full resync. Collection runs at minute granularity
rather than the local active-market three-second cadence. Deep reads and industry
research requests are persisted in `kv`, then processed one per `research` call
with up to three attempts. Cloud model calls use a 45-second request timeout and
skip industry follow-up searches to stay within the function lifetime.
The desktop TDX transport is unavailable in Vercel; HTTP market-data providers
remain enabled. `askill.py` carries a compatibility import substitution from
`mootdx.quotes` to `app.sources.tdx`; retain that substitution after regenerating
the vendor module. RSS disk caching uses the function's temporary directory;
ingested events remain in Postgres.
Check `/api/v1/status` for persisted poller results and Supabase
`net._http_response` / `cron.job_run_details` for scheduled delivery failures.

Storage verification: run `python -m pytest -q tests` from `backend/`. To also run
the Postgres tests, set `LANTERN_TEST_DATABASE_URL` to a **disposable** Postgres
database; tests clear the tables in its `lantern` schema. Never use the live
Supabase URL for that test variable. Without it, Postgres tests are skipped.

## Layout

- `backend/` FastAPI app. `app/sources/router.py` tries providers in order (Vibe-Research first,
  then Finnhub, Tushare, GLM web search) with a validation gate and circuit breakers.
  `app/pipeline/` ingests wires into Supabase Postgres (or local SQLite), dedupes and clusters stories; `app/enrich/` runs GLM;
  `app/scheduler.py` holds the pollers. `app/vendor/` is Vibe-Research's data layer (MIT).
  Regenerate `askill.py` / `gskill.py` from the two `SKILL.md` files rather than editing them.
- `frontend/` React 19 + Vite + Tailwind. `npm run i18n` rebuilds `zh.json` from the prototype's
  dictionary plus `zh.extra.json`.
- Tests: `cd backend && .venv/bin/python -m pytest -q tests`

System design and architecture diagrams: the "Lantern — System Design" doc (Implementation architecture tab).
