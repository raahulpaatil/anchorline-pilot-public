**Live dashboard:** https://anchorline-pilot-public.vercel.app/ (views: `/karthik`, `/family`, `/anand`)
**Repository:** https://github.com/raahulpaatil/anchorline-pilot-public

# Anchorline Capital: news-driven paper pilot

An autonomous system that reads public news and SEC filings, trades US stocks in an Alpaca **paper** account,
emails a report before every US open, and publishes a public dashboard. Paper trading only. Not investment advice.

## How it runs: one Vercel function, called every 15 minutes

    external pinger (every 15 min)  ->  GET /api/tick   (header: Authorization: Bearer <TICK_TOKEN>)
    api/tick.py                     ->  anchorline.serverless.run_tick: lock, load state, ONE bounded pass, save, publish, unlock
    Vercel Blob                     ->  state/state.sql (all state), export/state*.json (what the dashboard reads), lock/tick.json
    web/                            ->  static dashboard on the same deployment; /api/data tells it the Blob public URL

A call is built to finish inside Vercel Hobby's 60 seconds: a 48 s budget, every feed fetched in parallel, at most 24
article pages opened per call (the rest carry over to the next call, never recorded as "no signal"), and no step starts
unless enough time is left. Exits and fills always run first; scanning and entering yield when time is short.
It is safe to call twice at once: a lease in Blob lets exactly one call trade, the other returns 409 and does nothing.
Every job is keyed by day and slot, so repeating a call changes nothing. Orders carry a client id derived from the news
item, and a trade row is saved before its order leaves, so a call killed mid-way can never orphan a position.

Local runs still work: `python -m anchorline tick` does the same pass against `data/state.sql` (see Commands).

## Environment variables (Vercel project settings only)

`ALPACA_KEY_ID`, `ALPACA_SECRET_KEY`, `ALPACA_BASE_URL` (must be exactly `https://paper-api.alpaca.markets`),
`MAIL_ADDRESS`, `MAIL_PASSWORD`, `SMTP_HOST`, `SMTP_PORT`, `IMAP_HOST`, `TICK_TOKEN`, and `BLOB_READ_WRITE_TOKEN`
(injected by Vercel when a Blob store is connected). Nothing secret is in the repo or the dashboard.
`.env.example` lists names only. The published state omits mail bodies and any sender that is not the owner address.

## Commands

    python3 -m unittest discover -s tests -t .     # all mocked, no network
    python3 -m anchorline tick                     # one scan-and-trade pass
    python3 -m anchorline check                    # verify paper guard, keys, data feed, mailbox (prints no secrets)
    python3 -m anchorline export                   # rebuild data/state*.json from data/state.sql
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
