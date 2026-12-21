# NOVA Market Data

Public, read-only Toobit USDT-M perpetual market analysis.

- Scans 5m, 15m, 1h and 4h candles.
- Runs five strategy families: Trend Pullback, Breakout Retest, Liquidity Sweep Reversal, Range Mean Reversion and Momentum Continuation.
- Scans up to 50 liquid crypto perpetual contracts, with BTC included for market context.
- Uses exchange server time and excludes unfinished candles.
- Publishes confirmed setups at score 68+ and waiting-for-confirmation setups at score 55+ separately; weaker setups stay in diagnostics.
- Retains rejected entry-plan candidates and explicit rejection codes in background diagnostics.
- Provides entry, structural stop, two targets, risk percentage and net reward/risk when a plan passes feasibility checks.
- Does not fabricate historical order flow, order-book spread or derivatives data.
- `quality_score` is a ranking score, not a calibrated win probability. `probability` remains null until statistically calibrated.
- A provisional 0.16% round-trip cost assumption is used only for plan feasibility; actual fills, fees and funding can differ.
- No account credentials, private API keys, balances, or order execution.

## Scanner operation

The market scan is scheduled every five minutes via GitHub Actions. Scheduled jobs can be delayed; this is not a guaranteed real-time execution interval. The workflow runs regression tests before collecting data and refuses to publish when every timeframe fails.

The scanner obtains exchange server time, contract metadata and the 24-hour ticker, then retrieves up to 260 closed candles per selected symbol and timeframe. It aligns higher-timeframe and BTC context to each decision candle close to avoid look-ahead.

## Cloudflare edge API

- `/health`
- `/api/signals` — all current cloud setups
- `/api/signals/confirmed` — confirmed setups only
- `/api/signals/waiting` — waiting-for-confirmation setups only
- `/api/diagnostics` — rejected candidate reasons and scanner health
- `/api/news`
- `/api/news/state`

The Worker serves snapshots and rejects missing, future or stale timestamps. It does not run a persistent strategy process.

## News feed

The news collector runs on a requested ten-minute schedule and publishes `news/events.json`, `news/events.jsonl` and `news/state.json`. GDELT timestamps are publication/indexing proxies, not verified event-occurrence times. Collection gaps reset verified coverage so missing observations are not falsely classified as no-news periods.

## Data endpoint

Raw market snapshot:
https://raw.githubusercontent.com/nova-project-2026/-nova-market-data/main/signals.json

No Toobit account access or trading permissions are used.
