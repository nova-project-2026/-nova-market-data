# NOVA Market Edge — Cloudflare deployment

This repository includes a Cloudflare Worker entry point.

## Cloudflare Git integration settings

- Repository: `nova-project-2026/-nova-market-data`
- Production branch: `main`
- Root directory: repository root (leave blank)
- Build command: leave blank
- Deploy command: `npx wrangler deploy`
- Environment variables/secrets: none required

The Worker exposes `/health`, `/api/signals`, `/api/signals/confirmed`, `/api/signals/waiting`, `/api/diagnostics`, `/api/news` and `/api/news/state`. It is a read-only edge API; it does not access Toobit accounts, place orders, or store credentials.

## Processing architecture

GitHub Actions runs the market scanner on a requested five-minute schedule and the news collector on a requested ten-minute schedule. The scanner now calls the same five strategy-family rules and structural entry-plan logic ported from the NOVA Android StrategyEngine. It requests Toobit exchange server time, filters out unfinished candles, and aligns higher-timeframe/BTC context to each decision candle close.

GitHub scheduled jobs can be delayed. The Worker is not a permanently running process and does not itself execute strategy calculations. This architecture is scheduled cloud computation plus an edge API, not guaranteed continuous real-time 24/7 analysis.

## Freshness contract

For `/api/signals` and `/api/news`, the Worker requires a numeric millisecond `generated_at` timestamp, rejects timestamps more than five minutes in the future, and returns HTTP 503 when a snapshot is older than 25 minutes. Successful responses include `x-nova-generated-at`, `x-nova-age-seconds`, and `x-nova-freshness: fresh`.

The Android app must independently validate snapshot age, current price, entry distance and risk before treating a signal as actionable. A stale snapshot must never be shown as live.

## Deploy status

The Cloudflare Worker is not deployed by this repository branch. The current implementation is in the open draft PR and must be merged/deployed only after explicit approval and final live endpoint verification.
