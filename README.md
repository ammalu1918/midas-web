# midas-web

A small web app for the [midas](../midas) stock research agent. Allowlisted users sign in with
Google, request the weekly top-picks report or an analysis of one ticker, and read the markdown
report the agent produces.

## Deploying to AWS

One VM running Docker Compose (PostgreSQL, agent, web app, HTTPS proxy): see
[docs/deploy-aws.md](docs/deploy-aws.md) and the files in `deploy/`.

## Layout

Backend (`backend/midas_web/`): `main.py` builds the app; `core/` (settings, API helpers, sign-in, the database
store, users, admin, token usage), `market/` (market data, prices, watchlist, week ahead), `trading/` (the ledger,
paper portfolio, auto trades, My plan, day plan) and `reporting/` (reports and jobs, the weekly job and Saturday run,
track record, decisions, weekly review, the agent client). Frontend (`frontend/src/`): `api/` has one file per area
(`client.ts` re-exports them all), and `pages/` is grouped like the menu: `picks/`, `research/`, `performance/`,
`account/`.

## Architecture

- Browser (React SPA) talks only to the FastAPI backend, using a signed HttpOnly session cookie.
- FastAPI handles Google OIDC sign-in, the email allowlist and CSRF checks. Running jobs are held in
  memory; the allow list, completed reports, watchlists and cached prices are stored in PostgreSQL.
- The backend calls the midas A2A server (JSON-RPC over HTTP) and polls it when a job is read and
  every 15 seconds in the background. 
- The A2A bearer token (`MIDAS_A2A_TOKEN`) stays server-side and never reaches the browser.
- In production the backend also serves the built frontend from `frontend/dist`.

## Configuration

Set these in the environment (see `backend/.env.example`). They are validated at startup.

| Variable | Required | Description |
| --- | --- | --- |
| `GOOGLE_CLIENT_ID` | yes | Google OAuth client id |
| `GOOGLE_CLIENT_SECRET` | yes | Google OAuth client secret |
| `MIDAS_WEB_SESSION_SECRET` | yes | Random string of at least 32 characters used to sign session cookies; generate with `openssl rand -hex 32` |
| `MIDAS_WEB_DATABASE_URL` | yes | PostgreSQL connection URL; it holds the password |
| `MIDAS_WEB_DB_PASSWORD` | for Compose | Password of the local PostgreSQL in `docker-compose.yml` |
| `MIDAS_A2A_URL` | no | midas A2A server URL (default `http://127.0.0.1:9999/`) |
| `MIDAS_A2A_TOKEN` | no | Bearer token sent to the A2A server; must match the agent's |
| `MIDAS_WEB_BASE_URL` | yes | Public URL of this app, e.g. `https://midas.example.com`; `https` makes the cookie `Secure` |
| `POLYGON_API_KEY` | no | Polygon key for the price charts and the market overview, which are off without it; kept server-side |

## Database

PostgreSQL runs locally in Docker, listening on this machine only:

```sh
docker compose --env-file backend/.env up -d --wait db
```

The tables are created when the app starts. The database holds emails and symbols, so protect a
backup like `.env`. This writes one where Git ignores it, readable only by you:

```sh
(umask 077; docker compose exec -T db pg_dump -U midas midas_web > backend/data/backup.sql)
```

### Who may sign in

The allow list is in the database. A change applies to the person's next request, with no restart.
Run these with `MIDAS_WEB_DATABASE_URL` set, for example through `uv run --env-file`:

```sh
users="uv run --project backend --env-file backend/.env python -m midas_web.core.users"
$users list                           # administrators are marked "(admin)"
$users add friend@example.com         # add --admin to make them an Administrator too
$users remove friend@example.com
$users grant-admin friend@example.com
$users revoke-admin friend@example.com
```

Each command prints `added`, `removed`, `granted` or `revoked` (`unchanged` if there was nothing to
change). A refused change prints the reason and its code to stderr and exits non-zero, for example
`already on the list (ALREADY_ON_LIST)`. This includes `add` for an address that is already on the list:
it used to print "already allowed" and exit 0, and now fails. The old `allow` and `disallow` commands
no longer exist; use `add` and `remove`.

A new database has an empty list, so nobody can sign in until someone is added. If the database cannot
be reached, nobody is authorised.

#### Admin page

An Administrator sees an Admin link in the navigation. The `/admin` page lists who may sign in, adds and
removes people, grants and revokes the Administrator role, and shows a read-only audit of those changes.
Changes made with the commands above are audited too (as `cli`). The last Administrator cannot be removed
or demoted, and nobody can remove or demote themselves on the page.

#### Deploying the Admin page

1. Back up the database (see above).
2. Deploy. Startup applies migration 5 (the `is_admin` column and the `access_audit` table); everyone keeps
   signing in.
3. **There are no Administrators after deploy**, so `/admin` and `/api/admin/*` answer 403 to everyone and
   the link is hidden. Create the first one from the command line:

   ```sh
   $users grant-admin you@example.com    # or: $users add --admin new@example.com
   $users list                           # shows "you@example.com (admin)"
   ```

   They see the Admin link on their next page load. Until one exists, startup logs a warning naming this
   command.

**Locked out (no Administrator).** The app cannot reach zero Administrators, but editing the database by
hand can. Run `$users grant-admin <email>` (allowed from zero); if the person is not on the list, use
`$users add --admin <email>`.

**Rolling back.** Migration 5 only adds a column and a table, but older code refuses a newer schema
version.

1. Take a backup first; the audit rows cannot be recovered otherwise.
2. Revert the merge and redeploy the previous version.
3. Reset the schema version, leaving `is_admin` and `access_audit` in place:
   `DELETE FROM schema_version WHERE version >= 5;`
   The next deploy re-applies migration 5 cleanly and keeps the roles and the audit.
4. While the old version runs there is no Admin page, and changes made with its commands are not audited.

To remove the feature for good, after step 3 and the backup, also run
`DROP TABLE access_audit; DROP FUNCTION access_audit_insert_only(); ALTER TABLE allowed_users DROP COLUMN is_admin;`.

### Moving from SQLite

Once, with the app stopped and the new database still empty:

```sh
cp backend/data/midas_web.db backend/data/midas_web.db.before-postgres
uv run --project backend --env-file backend/.env python -m midas_web.core.import_sqlite backend/data/midas_web.db
```

It copies reports, watchlists and cached prices, adds the emails in `MIDAS_WEB_ALLOWED_EMAILS`, and
leaves the SQLite file as it was. After checking the counts, remove `MIDAS_WEB_ALLOWED_EMAILS` and
`MIDAS_WEB_DB` from `backend/.env`; the app no longer reads them.

## Create the Google OAuth client

1. In Google Cloud Console, open APIs & Services > Credentials > Create credentials > OAuth client ID.
2. Application type: Web application.
3. Add the authorized redirect URI `<MIDAS_WEB_BASE_URL>/auth/callback`
   (for dev: `http://localhost:8000/auth/callback`, or the Vite origin if you sign in through it).
4. Copy the client id and secret into `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`.

## Run the midas A2A server

In the midas repo:

```sh
MIDAS_A2A_TOKEN=<token> uv run --env-file .env python scripts/serve_a2a.py --db picks.duckdb
```

It listens on `127.0.0.1:9999`. Use the same token for `MIDAS_A2A_TOKEN` here.

## Development

Start the database first (see above).

```sh
uv run --project backend uvicorn --factory midas_web.main:create_app_from_env --port 8000
npm --prefix frontend run dev      # Vite proxies /api and /auth to the backend
```

## Production

```sh
make build        # builds frontend/dist
uv run --project backend uvicorn --factory midas_web.main:create_app_from_env --port 8000
```

uvicorn serves the API and `frontend/dist`.

## Day plan

The Day plan page shows one session's pre-market gaps and the plans of four intraday rules: entry
zone, stop, target, time exit and shares for a $10,000 account. All four rules failed their test
(midas `docs/validation/day_trading.md`), and the bars are about 15 minutes late. No orders and no
model. "Stop new plans" hides the plans in this browser; it does not turn auto trades off.

The app asks the agent for the latest day at start and at two minutes past each half hour, keeps
it in memory and answers the page from there, so a plan can be up to half an hour old on top of the
delay. A day asked for by date is kept for half an hour.

"Auto trade" buys a plan in the paper portfolio if the price trades in the entry zone before the
plan runs out, then sells at the stop, the target or the time exit. It acts only on prices not yet
shown when it was switched on, so it must be switched on before the plan runs out. "Add to
portfolio" instead records a buy now, at the latest price, with the plan's stop and target; nothing
sells that at the end of the day. The agent server must be running a midas version with the
`day_plan` request.

## My plan

The My plan page splits the paper portfolio into an index core (SPY) and a momentum part of 0 to
50%, 20% to begin with. The momentum part follows the newest saved momentum report: an equal slot
for each place on its shortlist, and a slot with no Buy stays in cash. Holdings not on the list are
sold, except ones an auto trade is working on. The page shows the trades; they are recorded only
when asked, all together, only from a report at most 10 days old, and only while the market is open. The mix as a whole has not
been backtested.

## Week ahead

The Week ahead page shows what moved in the last five sessions and what is scheduled: 2- and
10-year Treasury yields, consumer prices over a year, a dollar fund (UUP), how many liquid stocks
rose and fell, the eleven sector funds, each holding's stop, target and possible loss, its latest
headlines, and the newest momentum picks. No model and no forecast. Earnings dates are not
included (the price plan has none). The Fed and CPI dates are a list in `outlook.py`, taken from
federalreserve.gov and bls.gov; add a year to it when the page says it is running out.

With `MIDAS_WEB_MIDAS_DIR` set to the midas checkout, the app does the weekly job below by itself:
each weekend, or when it next starts, it refreshes the agent's data and saves the momentum top 10.

## This week (the weekly review)

The **This week** page (the old Weekly review; it is the home page, and the menu no longer lists Weekly top 10) opens with what needs a look, two one-line figures (loss if every stop is hit, picks against SPY) and one line per Buy that expands to its card. The page has tabs so it never scrolls far: Overview, Buys, Holdings, Scorecard (the scorecard and range calibration), Prediction (the not-validated next-month list) and Reports (run a new report or read a past one). Tab names are one word, without brackets, on every page. Paper portfolio has Holdings, Trade, Entries and Tax; Week ahead has Calendar, Rates, Breadth, Levels; Token costs has Types and Reports; Day plan has Plans, Gaps, Trades and Log. `/weekly` still works as a direct link. The **Weekly review** page (`GET /api/review`) reads the saved momentum reports and the paper portfolio and
stores nothing of its own. It shows alerts, what changed against the previous week's report (names added or dropped,
label, score and flag changes), a card for each Buy (why it screened, the plan labelled as a plan and not a forecast,
what would change the view, the stored evidence, flags), the paper holdings against the screen with sector and
position concentration, and a scorecard of every finished week against SPY, with a note while fewer than 26 weeks
exist. Alerts are worked out from state each time, so a condition shows once and goes when it clears: a stop reached
or within 3%, a review date that has come, a held Buy that left the list, and a missing or stale report or old prices.
It is research only; a PDF, e-mail, CSV import and correlation between holdings are not built.

## Monthly outlook

`GET /api/monthly-outlook` (shown on each Buy card of the Weekly review) gives a range of ordinary 21-session
outcomes from the name's own past returns, or from scaled volatility when under two years of closes exist, plus
base rates over non-overlapping months (share up, average, median, typical and worst drawdown, worst month) and
flags (low evidence, fat tails, not validated). It is labelled "outlook, not a forecast": no predicted price, no
target. Each outlook is stored once per name, day and method version in the insert-only `outlook_records` table
(schema 9). After 21 sessions it is scored, and the page shows how often the 68% and 90% ranges held;
probability statements stay off until 30 scored months agree with the stated ranges. Not built: earnings dates
(Polygon has none), a stored catalyst calendar (Fed and CPI dates come from the Week ahead
lists), implied volatility and score-bucket base rates.

Scenarios: **Write scenarios** on a Buy card sends the agent the computed range, base rates, plan, last month,
Fed and CPI dates inside the month and up to three unconfirmed headlines, each with an id. The agent writes
bull, base and bear text three times; the text is kept only if every number and cited id comes from what it was
sent, and the name is flagged unstable when the runs cite different evidence. It uses the AI model (a few cents),
runs only when asked, and is kept once for each name and day (schema 10, insert-only).

## Next-month prediction

The Weekly review ends with a **Next-month prediction (not validated)** card: the top 10 of a walk-forward model
with its stop levels and the rules for when to buy and sell (buy the first session after the signal Friday; sell after a
close at or below the stop, after a Friday below place 30 on the list, or after 8 weeks). It is always labelled
not validated, because its study did not pass (t-statistics 0.70 and 1.31, 2.24 needed); there is no probability and no
forecast price. The Saturday job makes the list with midas `scripts/predict_latest.py` (about ten minutes, once a
week, after the momentum report) and the agent serves the saved file, so the page costs nothing to open.
## Day plan log

Every plan the Day plan page sees is logged in the insert-only `day_plan_log` table (schema 11): once when it is
first seen, and again each time its outcome changes (waiting, open, stop, target, time), with the time the plan
was worked out and the first bar it may enter on. Open **Log of plans and outcomes** under the plans to read a
day's log (`GET /api/day-plan/log?day=`). Rows are never edited or removed; a trigger refuses it.

## Weekly job

So that no week is missed on the Weekly page's momentum results, run this on Saturdays, with the database and the agent server up:

    uv run --project backend --env-file backend/.env python -m midas_web.reporting.weekly_job --midas ../midas

It refreshes the agent's data and saves the momentum top 10, and exits with 1 if either fails.

## Paper portfolio

The Paper portfolio page is each person's own pretend portfolio: cash, buys and sells they enter, holdings,
the same deposits in SPY, and an estimated tax on realized gains (US rules, oldest shares first, at
rates the person enters; wash sales are flagged, not adjusted). Splits are applied; mergers and
spin-offs are not. It is not tax advice.
A holding may have a stop loss and a target: all its shares are sold when the price reaches one in
regular trading hours. Prices are 1-minute bars about 15 minutes late (Polygon), and a sale is dated
and priced as it happened; a minute that opens past a level fills at the open. The app looks every
minute while it runs, and catches up when it next starts. Auto trades work the same way. Nothing is
a real order. This adds database schema 8; to run older code, remove the `schema_version` rows above
its version.
It adds database schema 6 (`paper_entries`); older code refuses the newer schema until the
`schema_version` row 6 is removed.

## Checks

`make build lint test` (backend: ruff, mypy, pytest; frontend: lint, vitest).
The backend tests need PostgreSQL: `make test` starts a throwaway one in Docker (`test-db`, port
5433), or set `MIDAS_WEB_TEST_DATABASE_URL` to another server. They fail, never skip, without it.
The end-to-end smoke test alone: `uv run --project backend pytest backend/tests/test_e2e_smoke.py`.

## Known limitations

- Headlines the agent withheld as unconfirmed are shown with their publisher and link. They are
  claims a second publisher had not made, and may be wrong.
- Ranked results, weekly changes and stock pages come from the agent's `report-data` record. Reports
  saved without one (older reports, or a record that failed validation) show as text only. Scores
  are the agent's own; only cited metric values are checked against its data.
- The Weekly top 10 page runs a report with 1-20 names (default 10) in Momentum or Balanced mode,
  and lists past reports under "Past reports" (the old History page; `/history` and `/track-record`
  redirect). The agent-team switch and model pickers were removed from the page; the API still accepts
  them. This app needs a midas agent that
  accepts `record_orders` and keeps team and single-analyst runs, and each run's paper orders, apart.
- A report is kept for each model choice, so a different model is a new run that spends tokens.
  Database schema moves forward by two columns on `reports`; older code refuses the newer schema,
  so roll back by reverting and restoring the schema version, as for earlier migrations.
- A weekly report is dated the last Friday before today (UTC) and reused until the next Friday is
  over. Refresh the agent's data after Friday's close before the first request, or the report is
  saved without Friday's prices.
- Watchlists hold up to 20 symbols per user, each with its price and change on the day (about 15
  minutes late). "Analyze" there, or on a stock's page, starts a ticker report; viewing never does.
- The Track record page was removed; the weekly review's scorecard covers the comparison with SPY.
  The `/api/track-record` endpoint remains. Check your Polygon plan's limits and terms.
- The index bar shows ETFs that track each index (SPY, DIA, ONEQ), because the Polygon plan has
  no index data: the percentage is close to the index's, the price is the ETF's. Daily gainers and
  losers are US common stocks priced at $5 or more with $20M or more traded that day, leaving out
  stocks that split that day. Data may be delayed by your Polygon plan, and updates every 15
  minutes. After 4 PM Eastern the figures are the official closes; after-hours trades are ignored.
  None of it feeds reports or picks.
- The momentum strategy shows how it did over one week: fixed backtest figures from midas, and each
  saved momentum top 10 measured five trading days on (Buys in equal parts, before costs). It is not
  a forecast. The earnings-yield screen is no longer offered; its saved reports can still be read.
- Completed reports are saved to PostgreSQL. Jobs still running live in memory and are lost when the
  backend restarts.
- TLS is not handled here; terminate it in a reverse proxy in front (and use an `https` base URL).
- Agent runs take minutes and cost tokens; the weekly report is cached per week and settings (also
  across restarts, once saved), and each user may have one active weekly job and one active ticker
  job. A job fails only after status checks have failed for 5 minutes.
- The agent runs one task at a time, so queued jobs can wait for others to finish.
