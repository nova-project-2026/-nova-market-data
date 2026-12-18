#!/usr/bin/env python3
"""Build a compact, timestamped economic/political news feed for NOVA.

Runs in GitHub Actions. The Android app only downloads the prepared JSON;
it never calls GDELT or classifies headlines locally.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NEWS_DIR = ROOT / "news"
ARCHIVE = NEWS_DIR / "events.jsonl"
FEED = NEWS_DIR / "events.json"
STATE = NEWS_DIR / "state.json"
MAX_GAP_MS = 25 * 60 * 1000
WINDOW_MS = 14 * 24 * 60 * 60 * 1000
QUERY = (
    '("Federal Reserve" OR inflation OR CPI OR PCE OR "interest rate" OR '
    '"central bank" OR GDP OR "nonfarm payrolls" OR unemployment OR sanctions OR '
    'tariff OR election OR war OR invasion OR missile OR "military strike" OR coup OR '
    '"government shutdown" OR "bank failure" OR default OR "debt ceiling" OR '
    '"crypto regulation" OR SEC OR ETF OR hack OR bankruptcy)'
)
ECONOMIC = (
    "federal reserve", "fed rate", "interest rate", "central bank", "inflation", "cpi",
    "pce", "consumer price index", "producer price index", "nonfarm payroll", "payrolls",
    "employment situation", "labor market", "unemployment", "jobs report", "gdp", "fomc", "monetary policy",
    "treasury", "bond yield", "bank failure", "bank collapse", "default", "debt ceiling",
    "government shutdown", "liquidity crisis", "recession", "bankruptcy", "exchange hack",
    "exchange hacked",
)
POLITICAL = (
    "sanctions", "tariff", "election", "coup", "government collapse", "parliament",
    "president", "prime minister", "geopolitical", "diplomatic crisis", "trade war",
    "military strike", "airstrike", "invasion", "war ", "ceasefire", "missile",
    "nuclear deal", "nuclear talks", "blockade", "strait of hormuz", "regime change",
    "crypto regulation", "crypto ban", "etf approval", "etf rejection",
)
HIGH_IMPACT = (
    "rate decision", "rate hike", "rate cut", "fomc", "raises interest rates", "cuts interest rates",
    "interest rate hike", "interest rate cut", "rate increase", "rate decrease",
    "cpi", "pce", "nonfarm payroll",
    "emergency meeting", "sanctions", "tariff", "election", "government collapse",
    "coup", "invasion", "military strike", "airstrike", "war ", "missile",
    "bank failure", "bank collapse", "default", "government shutdown", "debt ceiling",
    "exchange hack", "exchange hacked", "crypto ban", "crypto regulation",
    "sec approves", "etf approval", "etf rejection",
)
TRUSTED = ("reuters.com", "apnews.com", "bloomberg.com", "ft.com", "wsj.com", "bbc.com",
           "cnbc.com", "marketwatch.com", "coindesk.com", "theblock.co", "cointelegraph.com",
           "usbank.com", "un.org", "europa.eu", "bbc.co.uk")


def classify(title: str, source: str) -> dict | None:
    text = title.lower()
    # Drop obvious historical/cultural uses of conflict terms that are not market events.
    if any(term in text for term in (
        "in history", "history of", "museum", "art of war", "historical novel",
        "video game", "movie review", "film review", "ancient warfare"
    )):
        return None
    e_hits = sum(term in text for term in ECONOMIC)
    p_hits = sum(term in text for term in POLITICAL)
    if not e_hits and not p_hits:
        return None
    if p_hits and any(term in text for term in (
        "war ", "invasion", "airstrike", "missile", "military strike", "ceasefire"
    )):
        category = "GEOPOLITICAL"
    elif p_hits:
        category = "POLITICAL"
    else:
        category = "ECONOMIC"
    impact_hits = sum(term in text for term in HIGH_IMPACT)
    trusted = source.endswith(".gov") or source.endswith(".int") or any(
        source.endswith(domain) for domain in TRUSTED
    )
    impact = min(5, 1 + min(2, e_hits + p_hits - 1) + int(impact_hits > 0) + int(trusted))
    title_norm = " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in title).split())
    crypto_terms = ("bitcoin", "btc", "ethereum", "ether", "crypto", "cryptocurrency", "digital asset", "stablecoin", "exchange", "etf")
    tags = set()
    # Broad macro and geopolitical shocks are relevant to the overall crypto complex.
    if e_hits or any(term in text for term in ("sanctions", "tariff", "war ", "invasion", "missile", "oil", "hormuz")):
        tags.update(("CRYPTO", "BTC", "ALTCOIN"))
    if any(term in text for term in crypto_terms):
        tags.add("CRYPTO")
    if "bitcoin" in text or " btc" in f" {text}":
        tags.add("BTC")
    if "ethereum" in text or " ether" in f" {text}":
        tags.add("ETH")
    if any(term in text for term in ("altcoin", "solana", "sol ", "xrp", "dogecoin", "memecoin")):
        tags.add("ALTCOIN")
    if any(term in text for term in ("oil", "opec", "strait of hormuz", "energy supply")):
        tags.add("OIL")
    if any(term in text for term in ("federal reserve", "fed ", "dollar", "treasury", "interest rate", "cpi", "pce")):
        tags.add("USD")
    if not tags:
        tags.add("CRYPTO")
    event_type = (
        "GEOPOLITICAL_CONFLICT" if category == "GEOPOLITICAL" else
        "MONETARY_POLICY" if any(x in text for x in ("fomc", "central bank", "interest rate", "rate decision")) else
        "INFLATION" if any(x in text for x in ("inflation", "cpi", "pce", "consumer price", "producer price")) else
        "EMPLOYMENT" if any(x in text for x in ("payroll", "jobs report", "unemployment", "employment situation")) else
        "SANCTIONS" if "sanction" in text else
        "TRADE_POLICY" if any(x in text for x in ("tariff", "trade war", "trade policy")) else
        "CRYPTO_REGULATION" if any(x in text for x in ("crypto regulation", "crypto ban", "sec approves", "etf approval")) else
        "CRYPTO_INFRASTRUCTURE" if any(x in text for x in ("exchange hack", "exchange hacked", "bankruptcy", "stablecoin")) else
        "BANKING_CREDIT" if any(x in text for x in ("bank failure", "bank collapse", "default", "debt ceiling", "liquidity crisis")) else
        "ELECTION" if "election" in text else "GENERAL"
    )
    region = (
        "IRAN_MIDDLE_EAST" if any(x in text for x in ("iran", "israel", "hormuz", "gaza", "lebanon", "yemen")) else
        "US" if any(x in text for x in ("federal reserve", "white house", "congress", "sec ", "treasury", "united states")) else
        "EUROPE" if any(x in text for x in ("european central bank", "ecb", "european union", "eurozone")) else
        "CHINA_EAST_ASIA" if any(x in text for x in ("china", "taiwan", "beijing", "south china sea")) else "GLOBAL"
    )
    reliability = 1.0 if source.endswith((".gov", ".int")) else (0.9 if trusted else 0.55)
    confidence = min(0.98, 0.35 + 0.12 * min(3, e_hits + p_hits) + 0.18 * reliability)
    story_key = hashlib.sha256(title_norm.encode()).hexdigest()[:20]
    return {
        "category": category, "impact": impact, "event_type": event_type,
        "asset_tags": sorted(tags), "region": region, "source_reliability": round(reliability, 2),
        "classification_confidence": round(confidence, 2), "story_key": story_key,
        "corroboration_count": 1,
    }


def _parse_article(title: str, link: str, source: str, stamp: str, source_provider: str) -> dict | None:
    title = title.strip()
    link = link.strip()
    source = source.strip().lower()
    if not title or not link or not source:
        return None
    try:
        if stamp.endswith("Z") and "T" in stamp and len(stamp) == 16:
            published = int(datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(
                tzinfo=timezone.utc
            ).timestamp() * 1000)
        else:
            from email.utils import parsedate_to_datetime
            published = int(parsedate_to_datetime(stamp).timestamp() * 1000)
    except (ValueError, TypeError, OverflowError):
        return None
    labels = classify(title, source)
    if not labels:
        return None
    event_id = hashlib.sha256(f"{link}|{published}".encode()).hexdigest()[:24]
    return {
        "id": event_id, "title": title[:400], "url": link,
        "source": source, "category": labels["category"],
        "impact": labels["impact"], "published_at": published,
        "collection_source": source_provider,
        "event_type": labels["event_type"],
        "asset_tags": labels["asset_tags"],
        "region": labels["region"],
        "source_reliability": labels["source_reliability"],
        "classification_confidence": labels["classification_confidence"],
        "story_key": labels["story_key"],
        "corroboration_count": labels["corroboration_count"],
        "timestamp_semantics": "publisher/GDELT publication-time proxy; not verified event occurrence time",
    }


def _fetch_gdelt() -> list[dict]:
    params = urllib.parse.urlencode({
        "query": QUERY, "mode": "ArtList", "format": "json",
        "maxrecords": "100", "timespan": "24h", "sort": "DateDesc",
    })
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + params
    request = urllib.request.Request(url, headers={"User-Agent": "NOVA-AI-Trader-NewsFeed/1.0"})
    payload = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except Exception:
            if attempt == 1:
                raise
            time.sleep(4)
    if not isinstance(payload.get("articles"), list):
        raise RuntimeError("GDELT response has no articles array")
    result = []
    for article in payload["articles"]:
        item = _parse_article(
            str(article.get("title") or ""), str(article.get("url") or ""),
            str(article.get("domain") or ""), str(article.get("seendate") or ""),
            "GDELT DOC 2.0"
        )
        if item:
            result.append(item)
    return result


def _fetch_google_news_rss() -> list[dict]:
    params = urllib.parse.urlencode({
        "q": QUERY + " when:1d", "hl": "en-US", "gl": "US", "ceid": "US:en"
    })
    url = "https://news.google.com/rss/search?" + params
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 NOVA-AI-Trader-NewsFeed/1.0"
    })
    with urllib.request.urlopen(request, timeout=15) as response:
        root = ET.fromstring(response.read())
    result = []
    for node in root.findall("./channel/item"):
        source_node = node.find("source")
        source = ""
        if source_node is not None:
            source = source_node.attrib.get("url", "") or (source_node.text or "")
        if source.startswith("http"):
            source = urllib.parse.urlparse(source).netloc
        item = _parse_article(
            node.findtext("title", ""), node.findtext("link", ""),
            source or "news.google.com", node.findtext("pubDate", ""),
            "Google News RSS fallback"
        )
        if item:
            result.append(item)
    return result


OFFICIAL_RSS_SOURCES = (
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("Bureau of Labor Statistics", "https://www.bls.gov/feed/bls_latest.rss"),
    ("SEC", "https://www.sec.gov/news/pressreleases.rss"),
    ("European Central Bank", "https://www.ecb.europa.eu/rss/press.html"),
    ("UN News", "https://news.un.org/feed/subscribe/en/news/all/rss.xml"),
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
)


def _child_text(node: ET.Element, wanted: str) -> str:
    for child in list(node):
        if child.tag.rsplit("}", 1)[-1].lower() == wanted.lower():
            return (child.text or "").strip()
    return ""


def _fetch_official_rss() -> tuple[list[dict], str]:
    results = []
    successful = []
    failures = []
    for label, url in OFFICIAL_RSS_SOURCES:
        try:
            request = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 NOVA-AI-Trader-NewsFeed/1.0",
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
            })
            with urllib.request.urlopen(request, timeout=12) as response:
                root = ET.fromstring(response.read())
            domain = urllib.parse.urlparse(url).netloc.lower()
            count_before = len(results)
            for node in root.iter():
                if node.tag.rsplit("}", 1)[-1].lower() not in ("item", "entry"):
                    continue
                title = _child_text(node, "title")
                link = ""
                for child in list(node):
                    if child.tag.rsplit("}", 1)[-1].lower() == "link":
                        link = (child.attrib.get("href") or child.text or "").strip()
                        if link:
                            break
                stamp = (_child_text(node, "pubDate") or _child_text(node, "published")
                         or _child_text(node, "updated") or _child_text(node, "date"))
                item = _parse_article(title, link or url, domain, stamp, f"Official RSS: {label}")
                if item:
                    results.append(item)
            successful.append(label)
            print(f"{label}: parsed {len(results) - count_before} matching headlines.")
        except Exception as exc:
            failures.append(f"{label}: {exc}")
            print(f"{label} RSS unavailable: {exc}")
    economic_sources = {"Federal Reserve", "Bureau of Labor Statistics", "SEC",
                        "European Central Bank", "BBC Business", "CoinDesk", "Cointelegraph"}
    political_sources = {"UN News", "BBC World"}
    if not (economic_sources.intersection(successful) and political_sources.intersection(successful)):
        raise RuntimeError(
            "Official RSS coverage incomplete; need at least one economic and one political source. "
            + "Successful=" + ", ".join(successful) + "; failures=" + "; ".join(failures)
        )
    provider = "Official RSS feeds: " + ", ".join(successful)
    return results, provider


def fetch_articles() -> tuple[list[dict], str]:
    try:
        return _fetch_gdelt(), "GDELT DOC 2.0"
    except Exception as gdelt_error:
        print(f"GDELT unavailable ({gdelt_error}); trying Google News RSS fallback.")
        try:
            return _fetch_google_news_rss(), "Google News RSS fallback"
        except Exception as rss_error:
            print(f"Google News RSS unavailable ({rss_error}); trying direct publisher feeds.")
            try:
                return _fetch_official_rss()
            except Exception as official_error:
                raise RuntimeError(
                    f"All news sources failed: GDELT={gdelt_error}; GoogleRSS={rss_error}; OfficialRSS={official_error}"
                )

def main() -> None:
    NEWS_DIR.mkdir(parents=True, exist_ok=True)
    now = int(time.time() * 1000)
    existing = []
    if ARCHIVE.exists():
        for line in ARCHIVE.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                if int(item.get("published_at", 0)) >= now - WINDOW_MS:
                    existing.append(item)
            except (ValueError, TypeError, json.JSONDecodeError):
                continue
    fresh, provider = fetch_articles()
    now = int(time.time() * 1000)
    fresh = [item for item in fresh
             if now - WINDOW_MS <= int(item["published_at"]) <= now + 5 * 60 * 1000]
    previous_state = {}
    if STATE.exists():
        try:
            previous_state = json.loads(STATE.read_text(encoding="utf-8"))
        except (ValueError, json.JSONDecodeError):
            previous_state = {}
    previous_end = int(previous_state.get("coverage_end", 0) or 0)
    previous_start = int(previous_state.get("coverage_start", 0) or 0)
    # Never claim continuous historical news coverage after a long collector outage.
    coverage_start = previous_start if previous_start and previous_end and now - previous_end <= MAX_GAP_MS else now
    coverage_start = max(coverage_start, now - WINDOW_MS)
    merged = {item["id"]: item for item in existing}
    for item in fresh:
        merged[item["id"]] = item
    events = sorted(merged.values(), key=lambda item: int(item["published_at"]))
    # Count independent publishers reporting the same normalized headline.
    source_groups: dict[str, set[str]] = {}
    for item in events:
        key = str(item.get("story_key") or item["id"])
        source_groups.setdefault(key, set()).add(str(item.get("source") or ""))
    for item in events:
        key = str(item.get("story_key") or item["id"])
        item["corroboration_count"] = max(1, len(source_groups.get(key, set())))
    # Bound repository and handset payload size without silently fabricating missing data.
    events = events[-3000:]
    archive_text = "".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n"
                           for item in events)
    ARCHIVE.write_text(archive_text, encoding="utf-8")
    feed = {
        "schema_version": 1,
        "provider": provider,
        "generated_at": now,
        "coverage_start": coverage_start,
        "coverage_end": now,
        "timestamp_semantics": "published_at is GDELT seendate, an indexing/publication proxy",
        "status": "ok",
        "event_count": len(events),
        "high_impact_count": sum(int(item["impact"]) >= 3 for item in events),
        "events": events,
    }
    FEED.write_text(json.dumps(feed, ensure_ascii=False, separators=(",", ":")) + "\n",
                    encoding="utf-8")
    STATE.write_text(json.dumps({"coverage_start": coverage_start, "coverage_end": now},
                                separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Published {len(events)} deduplicated events; fetched {len(fresh)} new rows.")


if __name__ == "__main__":
    main()
