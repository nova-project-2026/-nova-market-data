# NOVA Market Data

Public read-only Toobit USDT perpetual market signal snapshots.

- Scans 5m, 15m, 1h and 4h.
- Market scan is scheduled every five minutes via GitHub Actions; scheduled runs can be delayed.
- No exchange account credentials, private API keys, or order execution.
- `quality_score` is a ranking score, not a calibrated win probability.

Android/raw JSON endpoint:
https://raw.githubusercontent.com/nova-project-2026/-nova-market-data/main/signals.json

## NOVA cloud news feed

The `news-feed.yml` GitHub Actions workflow collects public GDELT DOC 2.0 headlines every 10 minutes, falls back to Google News RSS and direct official/publisher RSS feeds when GDELT or Google News rate-limit, classifies economic, political and geopolitical headlines, deduplicates them and publishes:

- `news/events.json`: compact client feed with event timestamps and verified collection-coverage boundaries.
- `news/events.jsonl`: rolling 14-day event archive.
- `news/state.json`: continuity marker used to reset the claimed coverage window after collector outages.

The Android app downloads only the prepared JSON file. It does not call GDELT, classify headlines, or maintain the cloud archive. GDELT `seendate` is an indexing/publication-time proxy, not a verified timestamp for when the underlying event occurred.

The collector uses public data and requires no API key. GitHub scheduled runs can be delayed and GDELT may rate-limit requests; retry logic is enabled. A collection gap longer than 25 minutes resets the verified comparison window so the backtest will not treat unobserved periods as "no news".

## Signal quality and freshness

The scanner ranks candidates using five explicit components: EMA alignment (25 points), trend separation relative to ATR (20), RSI momentum fit (20), last-candle confirmation (15), and recent directional consistency (20). The score is a technical-confluence ranking only; it is not a win probability and has not been statistically calibrated. The minimum publication score is 75.

The scanner removes the currently forming candle before analysis. Candle freshness is measured from the candle close, not its open; the latest closed candle is accepted only while its close age is within one interval plus a two-minute tolerance. The signal payload includes both candle open and close timestamps, plus age in seconds.

The Cloudflare edge API rejects signal/news snapshots older than 25 minutes and reports freshness headers for valid snapshots. This is a fail-closed guard against presenting stale cloud data as current. It does not make the scheduled GitHub Actions scanner a continuously running real-time process.
