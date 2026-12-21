from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
from strategy_engine import FRAMES_MS, analyze_strategy

BASE = "https://api.toobit.com"
FRAMES = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}
MINIMUM_QUALITY = 68
MINIMUM_WAITING_QUALITY = 55
MAX_SYMBOLS = 50
REQUEST_CONCURRENCY = 8
HISTORY_LIMIT = 260
NON_CRYPTO_CATEGORIES = {"stocks", "equities", "commodities", "forex", "indices"}


def rows(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "contracts", "list"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def is_crypto_contract(contract, listed_coins):
    symbol = str(contract.get("symbol", "")).upper()
    underlying = str(contract.get("underlying", "")).strip().upper()
    categories = {str(x).strip().lower() for x in (contract.get("categories") or [])}
    return (
        contract.get("status") == "TRADING"
        and symbol.endswith("-SWAP-USDT")
        and contract.get("quoteAsset") == "USDT"
        and bool(underlying)
        and underlying in listed_coins
        and not (categories & NON_CRYPTO_CATEGORIES)
    )


def extract_market_universe(info):
    if not isinstance(info, dict):
        raise RuntimeError("Toobit exchangeInfo response is not an object.")
    contracts = info.get("contracts")
    coins = info.get("coins")
    if not isinstance(contracts, list) or not isinstance(coins, list):
        raise RuntimeError("Toobit futures contracts/coin registry missing.")
    listed_coins = {
        str(x.get("coinId", "")).upper()
        for x in coins if isinstance(x, dict) and x.get("coinId")
    }
    if not listed_coins:
        raise RuntimeError("Toobit coin registry is empty; refusing unverified symbols.")
    symbols = [
        x["symbol"] for x in contracts
        if isinstance(x, dict) and x.get("symbol") and is_crypto_contract(x, listed_coins)
    ]
    if not symbols:
        raise RuntimeError("No verified USDT crypto perpetual contracts found.")
    return sorted(set(symbols))


def parse_quote_volume(payload):
    return {
        str(x.get("s")): float(x.get("qv", 0) or 0)
        for x in rows(payload)
        if isinstance(x, dict) and x.get("s")
    }


def normalize_closed_klines(payload, frame, now_ms):
    interval = FRAMES[frame]
    candles = []
    for row in rows(payload):
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        try:
            candle = [int(row[0]), *[float(row[i]) for i in range(1, 6)]]
        except (TypeError, ValueError, OverflowError):
            continue
        if not all(map(lambda x: isinstance(x, (int, float)), candle)):
            continue
        if candle[1] <= 0 or candle[2] <= 0 or candle[3] <= 0 or candle[4] <= 0 or candle[5] < 0:
            continue
        if candle[2] < max(candle[1], candle[4], candle[3]) or candle[3] > min(candle[1], candle[4]):
            continue
        # The API's newest row can still be forming. Keep only candles whose
        # scheduled close is at or before exchange server time.
        if candle[0] + interval <= now_ms:
            candles.append(candle)
    candles.sort(key=lambda x: x[0])
    deduped = []
    for candle in candles:
        if deduped and candle[0] == deduped[-1][0]:
            deduped[-1] = candle
        else:
            deduped.append(candle)
    return deduped[-HISTORY_LIMIT:]


def is_fresh_candle(candle_open_time, now_ms, interval_ms, tolerance_ms=120_000):
    close_time = int(candle_open_time) + interval_ms
    age = now_ms - close_time
    return 0 <= age <= interval_ms + tolerance_ms


async def fetch(client, path, params=None):
    response = await client.get(BASE + path, params=params)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") not in (None, 200, "200"):
        raise RuntimeError(f"Toobit API error: {payload.get('code')} {payload.get('msg', '')}")
    return payload


async def fetch_candles(client, semaphore, symbol, frame, now_ms):
    async with semaphore:
        payload = await fetch(client, "/quote/v1/klines", {
            "symbol": symbol,
            "interval": frame,
            "endTime": now_ms,
            "limit": HISTORY_LIMIT,
        })
    candles = normalize_closed_klines(payload, frame, now_ms)
    if len(candles) < 120:
        raise RuntimeError(f"insufficient closed history: {len(candles)}")
    if not is_fresh_candle(candles[-1][0], now_ms, FRAMES[frame]):
        raise RuntimeError("latest closed candle is stale")
    return candles


def signal_payload(signal, quote_volume, now_ms):
    plan = signal.get("entry_plan") or {}
    if not plan:
        return None
    if not signal.get("confirmed") and int(signal.get("quality_score", 0)) < MINIMUM_WAITING_QUALITY:
        return None
    age = max(0, (now_ms - int(signal["candle_close_time"])) // 1000)
    risk_pct = float(plan["risk_percent"])
    return {
        "symbol": signal["symbol"],
        "direction": signal["direction"],
        "timeframe": signal["timeframe"],
        "strategy": signal["strategy"],
        "regime": signal["regime"],
        "signal_state": signal["signal_state"],
        "confirmed": bool(signal["confirmed"]),
        "entry": plan["entry"],
        "entry_zone_low": plan["entry_zone_low"],
        "entry_zone_high": plan["entry_zone_high"],
        "stop_loss": plan["stop_loss"],
        "take_profit_1": plan["take_profit_1"],
        "take_profit_2": plan["take_profit_2"],
        "risk_percent": plan["risk_percent"],
        "risk_level": "LOW" if risk_pct < 1 else "MEDIUM" if risk_pct < 2.5 else "HIGH",
        "risk_reward_target_1": plan["risk_reward_target_1"],
        "net_reward_risk": plan["net_reward_risk"],
        "entry_plan_method": plan["method"],
        "quality_score": signal["quality_score"],
        "quality_components": signal["quality_components"],
        "probability": None,
        "probability_status": "NOT_CALIBRATED",
        "pattern_complete": signal["pattern_complete"],
        "entry_plan_rejection": signal["entry_plan_rejection"],
        "indicators": signal["indicators"],
        "higher_timeframe_directions": signal["higher_timeframe_directions"],
        "btc_context_move_pct": signal["btc_context_move_pct"],
        "quote_volume_24h": round(quote_volume, 2),
        "candle_open_time": signal["candle_open_time"],
        "candle_close_time": signal["candle_close_time"],
        "data_age_seconds": age,
        "reason": signal["reason"],
    }


async def scan_symbol(client, semaphore, symbol, btc_history, quote_volume, now_ms):
    history, errors = {}, {}
    async def one(frame):
        try:
            return frame, await fetch_candles(client, semaphore, symbol, frame, now_ms), None
        except Exception as exc:
            return frame, None, str(exc)
    results = await asyncio.gather(*(one(frame) for frame in FRAMES))
    for frame, candles, error in results:
        if candles is not None:
            history[frame] = candles
        else:
            errors[frame] = error

    signals, rejected = [], []
    for frame, candles in history.items():
        higher_frames = {
            "5m": ("15m", "1h"),
            "15m": ("1h", "4h"),
            "1h": ("4h",),
            "4h": (),
        }[frame]
        decision_time = candles[-1][0] + FRAMES[frame]
        higher = {
            tf: [bar for bar in history[tf] if bar[0] + FRAMES[tf] <= decision_time]
            for tf in higher_frames if tf in history
        }
        btc = btc_history.get(frame)
        if btc:
            btc = [bar for bar in btc if bar[0] + FRAMES[frame] <= decision_time]
        result = analyze_strategy(
            symbol=symbol,
            frame=frame,
            candles=candles,
            history=higher,
            btc_candles=btc,
            min_score=MINIMUM_QUALITY,
        )
        if result is not None:
            item = signal_payload(result, quote_volume.get(symbol, 0), now_ms)
            if item:
                signals.append(item)
            else:
                rejected.append({
                    "symbol": result["symbol"],
                    "timeframe": result["timeframe"],
                    "direction": result["direction"],
                    "strategy": result["strategy"],
                    "regime": result["regime"],
                    "quality_score": result["quality_score"],
                    "entry_plan_rejection": result["entry_plan_rejection"] or (
                        "LOW_QUALITY_SCORE" if result["quality_score"] < MINIMUM_WAITING_QUALITY else "NO_PUBLISHABLE_PLAN"
                    ),
                    "pattern_complete": result["pattern_complete"],
                    "candle_open_time": result["candle_open_time"],
                    "candle_close_time": result["candle_close_time"],
                })
    return signals, errors, rejected


async def main():
    limits = httpx.Limits(max_connections=REQUEST_CONCURRENCY, max_keepalive_connections=REQUEST_CONCURRENCY)
    async with httpx.AsyncClient(timeout=25, limits=limits) as client:
        server = await fetch(client, "/api/v1/time")
        now_ms = int(server.get("serverTime") or 0)
        if now_ms <= 0:
            raise RuntimeError("Toobit server time unavailable.")
        info = await fetch(client, "/api/v1/exchangeInfo")
        universe = extract_market_universe(info)
        try:
            volume = parse_quote_volume(await fetch(client, "/quote/v1/contract/ticker/24hr"))
        except Exception:
            volume = {}
        ranked = sorted(universe, key=lambda symbol: volume.get(symbol, 0), reverse=True)
        selected = ranked[:MAX_SYMBOLS]
        btc_symbol = next((s for s in universe if s.upper() == "BTC-SWAP-USDT"), None)
        if btc_symbol and btc_symbol not in selected:
            selected[-1:] = [btc_symbol]
        semaphore = asyncio.Semaphore(REQUEST_CONCURRENCY)
        btc_history = {}
        if btc_symbol:
            async def btc_one(frame):
                try:
                    return frame, await fetch_candles(client, semaphore, btc_symbol, frame, now_ms)
                except Exception:
                    return frame, None
            for frame, candles in await asyncio.gather(*(btc_one(frame) for frame in FRAMES)):
                if candles:
                    btc_history[frame] = candles

        results = await asyncio.gather(*(
            scan_symbol(client, semaphore, symbol, btc_history, volume, now_ms)
            for symbol in selected
        ), return_exceptions=True)

    signals, rejected, symbol_errors = [], [], {}
    frame_counts = {frame: {"scanned_symbols": 0, "signals_count": 0, "errors": 0} for frame in FRAMES}
    for symbol, result in zip(selected, results):
        if isinstance(result, BaseException):
            symbol_errors[symbol] = str(result)
            continue
        found, errors, rejected_found = result
        signals.extend(found)
        rejected.extend(rejected_found)
        for frame in FRAMES:
            frame_counts[frame]["scanned_symbols"] += 1
            if frame in errors:
                frame_counts[frame]["errors"] += 1
            frame_counts[frame]["signals_count"] += sum(1 for x in found if x["timeframe"] == frame)
        if errors:
            symbol_errors[symbol] = errors

    signals.sort(key=lambda x: (
        x["confirmed"], x["quality_score"], -x["risk_percent"], x["quote_volume_24h"]
    ), reverse=True)
    successful_frames = sum(1 for x in frame_counts.values() if x["scanned_symbols"] > x["errors"])
    if successful_frames == 0:
        raise RuntimeError("All timeframe scans failed; refusing to publish.")
    snapshot = {
        "service": "NOVA read-only Toobit USDT-M five-family strategy scanner",
        "generated_at": now_ms,
        "exchange_server_time": now_ms,
        "intervals": list(FRAMES),
        "minimum_quality": MINIMUM_QUALITY,
        "minimum_waiting_quality": MINIMUM_WAITING_QUALITY,
        "symbols_considered": len(selected),
        "signals_count": len(signals),
        "rejected_candidate_count": len(rejected),
        "rejected_candidates": rejected,
        "confirmed_count": sum(1 for x in signals if x["confirmed"]),
        "waiting_count": sum(1 for x in signals if not x["confirmed"]),
        "signals": signals,
        "interval_status": frame_counts,
        "symbol_errors": symbol_errors,
        "strategy_families": [
            "Trend Pullback", "Breakout Retest", "Liquidity Sweep Reversal",
            "Range Mean Reversion", "Momentum Continuation"
        ],
        "quality_note": "quality_score is a ranking score, not a calibrated win probability.",
        "probability_note": "No calibrated win probability is available.",
        "execution_cost_assumption": "0.16% round-trip estimate used for plan feasibility; not a guaranteed fee/fill model.",
        "account_access": False,
        "trading_enabled": False,
    }
    Path("signals.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Published five-family snapshot:", len(signals), "signals")


if __name__ == "__main__":
    asyncio.run(main())
