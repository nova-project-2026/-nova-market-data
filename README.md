# NOVA Market Data

Public read-only Toobit USDT perpetual market signal snapshots.

- Scans 5m, 15m, 1h and 4h.
- Runs every 15 minutes via GitHub Actions; can also be started manually.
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
