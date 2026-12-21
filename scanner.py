from __future__ import annotations
import asyncio, json, time
from pathlib import Path
import httpx

BASE = "https://api.toobit.com"
FRAMES = {"5m": 300000, "15m": 900000, "1h": 3600000, "4h": 14400000}
MINIMUM_QUALITY = 75

def rows(x):
    if isinstance(x, list): return x
    if isinstance(x, dict):
        for k in ("data", "contracts"):
            if isinstance(x.get(k), list): return x[k]
    return []

def ema(v, n):
    a = 2 / (n + 1)
    z = sum(v[:n]) / n
    for x in v[n:]: z = a * x + (1 - a) * z
    return z

def rsi(v, n=14):
    d = [v[i] - v[i - 1] for i in range(1, len(v))]
    g = sum(max(x, 0) for x in d[:n]) / n
    l = sum(max(-x, 0) for x in d[:n]) / n
    for x in d[n:]:
        g = ((n - 1) * g + max(x, 0)) / n
        l = ((n - 1) * l + max(-x, 0)) / n
    return 100 if l == 0 else 100 - 100 / (1 + g / l)

NON_CRYPTO_CATEGORIES = {"stocks", "equities", "commodities", "forex", "indices"}

def is_crypto_contract(contract, listed_coins):
    symbol = str(contract.get("symbol", "")).upper()
    underlying = str(contract.get("underlying", "")).strip().upper()
    category_names = {str(x).strip().lower() for x in (contract.get("categories") or [])}
    if contract.get("status") != "TRADING" or not symbol.endswith("-SWAP-USDT"):
        return False
    if not underlying or contract.get("quoteAsset") != "USDT":
        return False
    return underlying in listed_coins and not (category_names & NON_CRYPTO_CATEGORIES)

def is_fresh_candle(candle_open_time, now_ms, interval_ms, tolerance_ms=120_000):
    # The candle is considered fresh from its close, not its open.
    candle_close_time = int(candle_open_time) + interval_ms
    age_since_close = now_ms - candle_close_time
    return 0 <= age_since_close <= interval_ms + tolerance_ms

def score_setup(bars, side, fast, slow, momentum, atr):
    """Deterministic 0-100 ranking score; not a win-probability estimate."""
    close = float(bars[-1][4])
    ema_alignment = (12.5 if (fast > slow if side == "LONG" else fast < slow) else 0) + (12.5 if (close > fast if side == "LONG" else close < fast) else 0)
    separation = min(20.0, abs(fast - slow) / atr / 0.75 * 20.0)
    target_rsi = 59.0 if side == "LONG" else 41.0
    momentum_score = max(0.0, 20.0 - abs(momentum - target_rsi) * 1.1)
    last = bars[-1]
    op, hi, lo, cl = map(float, (last[1], last[2], last[3], last[4]))
    candle_range = max(hi - lo, 1e-12)
    body = (cl - op) / candle_range if side == "LONG" else (op - cl) / candle_range
    close_location = (cl - lo) / candle_range if side == "LONG" else (hi - cl) / candle_range
    candle_score = max(0.0, min(8.0, body * 8.0)) + max(0.0, min(7.0, close_location * 7.0))
    recent = [float(b[4]) - float(a[4]) for a, b in zip(bars[-6:-1], bars[-5:])]
    aligned = sum(1 for move in recent if (move > 0 if side == "LONG" else move < 0))
    consistency = aligned * 4.0
    parts = {
        "ema_alignment": round(ema_alignment, 1),
        "trend_separation": round(separation, 1),
        "momentum": round(momentum_score, 1),
        "candle_confirmation": round(candle_score, 1),
        "recent_consistency": round(consistency, 1)
    }
    return round(sum(parts.values())), parts

def analyze(symbol, frame, bars):
    if len(bars) < 60: return None
    c = [float(x[4]) for x in bars]
    if any(x <= 0 for x in c): return None
    fast, slow, mom = ema(c, 20), ema(c, 50), rsi(c)
    tr = [max(float(b[2]) - float(b[3]), abs(float(b[2]) - float(a[4])), abs(float(b[3]) - float(a[4]))) for a, b in zip(bars[:-1], bars[1:])]
    atr = sum(tr[-14:]) / 14
    if atr <= 0: return None
    long_score, long_parts = score_setup(bars, "LONG", fast, slow, mom, atr)
    short_score, short_parts = score_setup(bars, "SHORT", fast, slow, mom, atr)
    side, quality, parts = ("LONG", long_score, long_parts) if long_score >= short_score else ("SHORT", short_score, short_parts)
    if quality < MINIMUM_QUALITY: return None
    if (side == "LONG" and mom >= 72) or (side == "SHORT" and mom <= 28): return None
    entry = c[-1]
    dist = 1.5 * atr
    stop = entry - dist if side == "LONG" else entry + dist
    t1 = entry + 2 * dist if side == "LONG" else entry - 2 * dist
    t2 = entry + 3 * dist if side == "LONG" else entry - 3 * dist
    risk = dist / entry * 100
    return {
        "symbol": symbol, "direction": side, "timeframe": frame,
        "entry": round(entry, 10), "stop_loss": round(stop, 10),
        "take_profit_1": round(t1, 10), "take_profit_2": round(t2, 10),
        "risk_reward_target_1": 2.0, "risk_percent": round(risk, 3),
        "risk_level": "LOW" if risk < 1 else "MEDIUM" if risk < 2.5 else "HIGH",
        "quality_score": quality, "quality_components": parts,
        "probability": None, "probability_status": "NOT_CALIBRATED",
        "indicators": {"ema20": round(fast, 10), "ema50": round(slow, 10), "rsi14": round(mom, 2), "atr14": round(atr, 10)},
        "candle_open_time": int(bars[-1][0]),
        "candle_close_time": int(bars[-1][0]) + FRAMES[frame]
    }

async def fetch(client, path, params=None):
    response = await client.get(BASE + path, params=params)
    response.raise_for_status()
    return response.json()

def extract_market_universe(info):
    if not isinstance(info, dict):
        raise RuntimeError("Toobit exchangeInfo response is not an object.")
    contracts = info.get("contracts", [])
    listed_coins = {
        str(x.get("coinId", "")).upper()
        for x in (info.get("coins", []) or [])
        if isinstance(x, dict) and x.get("coinId")
    }
    if not isinstance(contracts, list) or not listed_coins:
        raise RuntimeError("Toobit contracts/coin registry missing; refusing to publish an unverified universe.")
    symbols = [
        x["symbol"] for x in contracts
        if isinstance(x, dict) and x.get("symbol") and is_crypto_contract(x, listed_coins)
    ]
    if not symbols:
        raise RuntimeError("No verified USDT crypto perpetual contracts found in Toobit exchangeInfo.")
    return symbols

def parse_quote_volume(ticker_payload):
    ticks = rows(ticker_payload)
    return {
        x.get("s"): float(x.get("qv", 0) or 0)
        for x in ticks if isinstance(x, dict) and x.get("s")
    }

async def scan_frame(client, frame, symbols, volume):
    ranked_symbols = sorted(symbols, key=lambda s: volume.get(s, 0), reverse=True)
    selected = ranked_symbols[:50] if volume else ranked_symbols[:30]
    sem = asyncio.Semaphore(5)
    async def one(symbol):
        async with sem:
            try:
                now = int(time.time() * 1000)
                step = FRAMES[frame]
                data = rows(await fetch(client, "/quote/v1/klines", {"symbol": symbol, "interval": frame, "startTime": now - step * 999, "endTime": now, "limit": 1000}))
                if len(data) < 61: return None
                data = data[:-1]
                if not is_fresh_candle(data[-1][0], now, step): return None
                signal = analyze(symbol, frame, data)
                if not signal: return None
                signal["quote_volume_24h"] = round(volume.get(symbol, 0), 2)
                signal["data_age_seconds"] = max(0, (now - signal["candle_close_time"]) // 1000)
                return signal
            except Exception:
                return None
    found = [x for x in await asyncio.gather(*(one(s) for s in selected)) if x]
    return found, {"ok": True, "scanned_symbols": len(selected), "signals_count": len(found)}

async def main():
    async with httpx.AsyncClient(timeout=20) as client:
        # Exchange metadata and the all-symbol ticker are shared across all
        # four timeframes. The ticker endpoint has a substantially higher
        # request weight when queried without a symbol.
        info = await fetch(client, "/api/v1/exchangeInfo")
        symbols = extract_market_universe(info)
        try:
            volume = parse_quote_volume(await fetch(client, "/quote/v1/contract/ticker/24hr"))
        except Exception:
            volume = {}
        results = await asyncio.gather(
            *(scan_frame(client, frame, symbols, volume) for frame in FRAMES),
            return_exceptions=True
        )
    signals, status, errors = [], {}, []
    for frame, result in zip(FRAMES, results):
        if isinstance(result, BaseException):
            status[frame] = {"ok": False, "error": str(result)}
            errors.append(frame + ": " + str(result))
        else:
            found, meta = result
            signals.extend(found)
            status[frame] = meta
    signals.sort(key=lambda x: (x["quality_score"], -x["risk_percent"], x["quote_volume_24h"]), reverse=True)
    if not any(x.get("ok") for x in status.values()):
        raise RuntimeError("All timeframe scans failed; refusing to publish.")
    snapshot = {
        "service": "NOVA read-only Toobit futures scanner",
        "generated_at": int(time.time() * 1000), "intervals": list(FRAMES),
        "minimum_quality": MINIMUM_QUALITY, "signals_count": len(signals),
        "signals": signals, "interval_status": status, "errors": errors,
        "quality_note": "quality_score ranks technical setup confluence and is not a win probability.",
        "probability_note": "No calibrated win probability is available yet.",
        "account_access": False, "trading_enabled": False
    }
    Path("signals.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Published snapshot:", len(signals), "signals")

if __name__ == "__main__":
    asyncio.run(main())
