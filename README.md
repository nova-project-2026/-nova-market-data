# NOVA Market Data

Public, read-only Toobit USDT-M perpetual market analysis.

- Scans 5m, 15m, 1h and 4h candles.
- Runs the cloud five-family strategy engine: Trend Pullback, Breakout Retest, Liquidity Sweep Reversal, Range Mean Reversion and Momentum Continuation.
- Scans up to 50 liquid crypto perpetual contracts, with BTC included for market context.
- Uses exchange server time and excludes unfinished candles.
- Publishes confirmed and waiting-for-confirmation setups separately through `confirmed` / `signal_state` fields.
- Retains rejected entry-plan candidates and explicit rejection codes in the background `rejected_candidates` diagnostics.
- Entry, structural stop, two targets, risk percentage and net reward/risk are returned when the plan passes feasibility checks.
- Historical order flow, order-book spread and derivatives are not fabricated. Their absence is reflected in the score.
- `quality_score` is a ranking score, not a calibrated win probability. `probability` remains null until statistically calibrated.\n- Cloud API exposes confirmed and waiting setups separately; rejected plans are available only from the diagnostics endpoint.
- A provisional 0.16% round-trip cost assumption is used only for plan feasibility; actual fills, fees and funding can differ.
- No account credentials, private API keys, balances, or order execution.

## Scanner operation

The market scan is scheduled every five minutes via GitHub Actions. Scheduled jobs can be delayed, and the five-minute schedule is not a guaranteed real-time execution interval. The workflow runs regression tests before collecting data. It refuses to publish when every timeframe fails.

The scanner obtains exchange time, contract metadata and the 24-hour ticker, then retrieves up to 260 closed candles per selected symbol and timeframe. It aligns higher-timeframe and BTC context to the decision candle close to avoid look-ahead.

## Cloudflare edge API

The Worker exposes:
- `/health`
- `/api/signals`
- `/api/news`
- `/api/news/state`

It serves GitHub snapshots and rejects missing, future or stale timestamps. It does not itself run a persistent strategy process.

## News feed

The `news-feed.yml` workflow collects public economic, political and geopolitical headlines every 10 minutes, then publishes `news/events.json`, `news/events.jsonl` and `news/state.json`. GDELT timestamps are publication/indexing proxies, not verified event-occurrence times. Collection gaps reset verified coverage so missing observations are not falsely classified as no-news periods.

## Data endpoints

Raw market snapshot:
https://raw.githubusercontent.com/nova-project-2026/-nova-market-data/main/signals.json

No Toobit account access or trading permissions are used.
