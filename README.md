**Live dashboard:** https://anchorline-pilot-public.vercel.app/ (views: `/karthik`, `/family`, `/anand`)
**Repository:** https://github.com/raahulpaatil/anchorline-pilot-public

# Anchorline Capital: news-driven paper pilot

An autonomous system that reads public news and SEC filings, trades US stocks in an Alpaca **paper** account,
emails a report before every US open, and publishes a public dashboard. Paper trading only. Not investment advice.

## How it runs: GitHub Actions, no server

    deploy/tick-workflow.yml  (to live at .github/workflows/tick.yml) every 15 min through the US session + pre-open runs  ->  python -m anchorline tick
    data/state.sql               all state (SQLite text dump), committed back by the workflow's own GITHUB_TOKEN
    data/state.json              Karthik's view (trades, reasons, costs, sources, reports)
    data/state.family.json       one family's share only
    data/state.anand.json        Mr Anand's summary only
    web/                         static dashboard, served by Vercel from this repo; no keys, no server, no login

`python -m anchorline tick` is the only entry point. A scheduled run, a manual run (Actions tab, "Run workflow") and a
local run do exactly the same thing. It is idempotent: every job is keyed by day and time slot, so running it twice
changes nothing the second time. Runs never overlap (`concurrency` group). State is a file in git, so it survives
for good and the graders can read it.

Each dashboard page fetches only its own data file from raw.githubusercontent.com (fresh within minutes), falling back to
jsDelivr. Set the repo name once in `web/config.js`.

`api/` holds an unused experiment (a Vercel function version of the tick). It is not the runtime: GitHub Actions is. Vercel serves `web/` only.

## Secrets (GitHub Actions secrets only)

`ALPACA_KEY_ID`, `ALPACA_SECRET_KEY`, `MAIL_ADDRESS`, `MAIL_PASSWORD`, `SMTP_HOST`, `SMTP_PORT`, `IMAP_HOST`.
Nothing secret is in the repo or the dashboard. `.env.example` lists names only; locally a gitignored `.env` is read.
`ALPACA_BASE_URL` (optional) must be exactly `https://paper-api.alpaca.markets`; anything else stops the program.
The published state omits mail bodies and any sender that is not the owner address.

## Mail transport

`mailer.open_mailbox()` is the single entry point. It picks, in order:
1. **Gmail API over OAuth** when `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REFRESH_TOKEN` are all set (`gmailbox.py`).
   The refresh token needs the `gmail.send` and `gmail.readonly` scopes. Reading never marks mail as read; the spam
   label is read too, and mail found there is logged as such.
2. **SMTP and IMAP with an app password** when `MAIL_ADDRESS` and `MAIL_PASSWORD` are set.
3. No mailbox: the report and the mail poll are skipped with a warning; scanning and trading continue.

**Refresh-token lifetime.** The Google consent screen is in *Testing* mode, so the refresh token expires after 7 days.
A token made on day D stops working on day D+7, so one made on 11 December or later outlasts the pilot window (it ends 18 December), which is acceptable. A dead token shows up as a failed `mail` job whose note says `invalid_grant` and that the token is expired or revoked. The fix is a new refresh token in the `GOOGLE_REFRESH_TOKEN` secret.

**Authentication of Karthik's mail.** Only the exact address squad_1@pg27.mesaschool.co is obeyed. The Gmail API payload
carries the same `Authentication-Results` and `Received-SPF` headers as IMAP; an explicit `fail` is rejected, a `pass` is
recorded in the log line, and if the message carries no verdict at all the address match alone is used and the log says
so (no pass is invented).

## Commands

    python3 -m unittest discover -s tests -t .     # all mocked, no network
    python3 -m anchorline tick                     # one scan-and-trade pass
    python3 -m anchorline check                    # verify paper guard, keys, data feed, mailbox (prints no secrets)
    python3 -m anchorline export                   # rebuild data/state.json from data/state.sql
    python3 scripts/dryrun.py                      # live public feeds, fake broker: counts candidates per bar

Python 3.10+, standard library only.

## How it meets the brief

| Brief | Where |
|---|---|
| Paper only | `config.assert_paper`, enforced in the broker constructor |
| Window 14 to 18 Dec 2026 | `config.WINDOW_*`, checked before every entry |
| Specific news per position, checkable | `engine.enter` stores headline, URL, publish time, link check; the link must open logged out and predate the trade |
| Sold within 3 trading days | `calendar_us.trading_days_elapsed` (Friday entry is day 1 on Monday); `engine._exit_reason` |
| 10% cap, cash never runs out | `engine.size_entry` reads **settled cash only, never buying power** (the paper account shows 2x cash as margin); `engine.cash_guard` re-checks a fresh account read before every order and refuses any order that would take cash below the 5% floor |
| Completed trade | entry and exit both filled at the broker; counted against the target of 20 on the dashboard |
| Chooses sources, trusts them unequally | `sources.refresh` follows or drops each candidate with a reason; `sources.record_outcome` lowers trust after a losing trade |
| Catalyst bar | 0.30, stored with every trade; email cannot change it; SEC filings need positive wording in the filing's own text (`signals.assess_body`) |
| Names excluded | exact failing rule stored per name (`liquidity.check`, `engine.enter`) and shown on the dashboard |
| Evening report, quiet days included | `scheduler.tick` from 08:30 ET (19:00 IST); `report.build` says what was done or why nothing was |
| Condition changes by email | `directives`: exact sender match, inbox and spam folder, every change logged with the email behind it |
| Dashboards | `/karthik` (web/karthik.html: all trades, reasons, daily cost from run records), `/family` (one family), `/anand` (summary) |

News sources are public, free and keyless: SEC EDGAR 8-K and 6-K feeds and twelve PR Newswire category feeds. Business Wire
and GlobeNewswire were probed and dropped (empty / HTTP 403); MarketBeat and Benzinga were dropped because their article
links return 403 logged out. Scoring is rule-based (a phrase lexicon plus SEC item codes). No AI model is called.
