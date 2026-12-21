from __future__ import annotations

from math import isfinite, sqrt
from typing import Any

FRAMES_MS = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}
STRATEGY_FAMILIES = (
    "Trend Pullback",
    "Breakout Retest",
    "Liquidity Sweep Reversal",
    "Range Mean Reversion",
    "Momentum Continuation",
)


def _ema(values: list[float], period: int) -> float:
    if len(values) < period:
        raise ValueError("insufficient EMA history")
    alpha = 2.0 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1.0 - alpha) * value
    return result


def _rsi(values: list[float], period: int = 14) -> float:
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    if len(changes) < period:
        return 50.0
    gains = sum(max(x, 0.0) for x in changes[:period]) / period
    losses = sum(max(-x, 0.0) for x in changes[:period]) / period
    for change in changes[period:]:
        gains = ((period - 1) * gains + max(change, 0.0)) / period
        losses = ((period - 1) * losses + max(-change, 0.0)) / period
    return 100.0 if losses == 0 else 100.0 - 100.0 / (1.0 + gains / losses)


def _true_ranges(candles: list[list[Any]]) -> list[float]:
    return [
        max(
            float(cur[2]) - float(cur[3]),
            abs(float(cur[2]) - float(prev[4])),
            abs(float(cur[3]) - float(prev[4])),
        )
        for prev, cur in zip(candles[:-1], candles[1:])
    ]


def _atr(candles: list[list[Any]], period: int = 14) -> float:
    ranges = _true_ranges(candles)
    if len(ranges) < period:
        return 0.0
    return sum(ranges[-period:]) / period


def _adx(candles: list[list[Any]], period: int = 14) -> float:
    if len(candles) < period * 2 + 1:
        return 0.0
    tr, plus_dm, minus_dm = [], [], []
    for prev, cur in zip(candles[:-1], candles[1:]):
        up = float(cur[2]) - float(prev[2])
        down = float(prev[3]) - float(cur[3])
        tr.append(max(float(cur[2]) - float(cur[3]), abs(float(cur[2]) - float(prev[4])), abs(float(cur[3]) - float(prev[4]))))
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
    sm_tr, sm_plus, sm_minus = sum(tr[:period]), sum(plus_dm[:period]), sum(minus_dm[:period])
    dx = []

    def append_dx() -> None:
        plus = 100.0 * sm_plus / sm_tr if sm_tr > 0 else 0.0
        minus = 100.0 * sm_minus / sm_tr if sm_tr > 0 else 0.0
        dx.append(100.0 * abs(plus - minus) / (plus + minus) if plus + minus > 0 else 0.0)

    append_dx()
    for i in range(period, len(tr)):
        sm_tr = sm_tr - sm_tr / period + tr[i]
        sm_plus = sm_plus - sm_plus / period + plus_dm[i]
        sm_minus = sm_minus - sm_minus / period + minus_dm[i]
        append_dx()
    if len(dx) < period:
        return sum(dx) / len(dx)
    value = sum(dx[:period]) / period
    for item in dx[period:]:
        value = ((period - 1) * value + item) / period
    return value


def _entry_plan(direction: str, candles: list[list[Any]]) -> tuple[dict | None, str]:
    if len(candles) < 60:
        return None, "INSUFFICIENT_CANDLES"
    data = candles[-80:]
    price = float(data[-1][4])
    if not isfinite(price) or price <= 0:
        return None, "INVALID_PRICE"
    atr = _atr(data)
    if not isfinite(atr) or atr <= 0:
        return None, "INVALID_ATR"
    long = direction == "LONG"
    sign = 1.0 if long else -1.0
    swing_window = data[-13:-1]
    swing = min(float(x[3]) for x in swing_window) if long else max(float(x[2]) for x in swing_window)
    stop = min(swing, price - 0.9 * atr) - 0.18 * atr if long else max(swing, price + 0.9 * atr) + 0.18 * atr
    risk = abs(price - stop)
    if risk <= 0 or not isfinite(risk):
        return None, "INVALID_STOP_DISTANCE"
    risk_pct = risk / price * 100.0
    if risk_pct > 3.0:
        return None, "RISK_TOO_HIGH"

    pivots = []
    for i in range(2, len(data) - 2):
        x = data[i]
        if long and float(x[2]) >= float(data[i-1][2]) and float(x[2]) >= float(data[i-2][2]) and float(x[2]) > float(data[i+1][2]) and float(x[2]) > float(data[i+2][2]) and float(x[2]) > price:
            pivots.append(float(x[2]))
        if not long and float(x[3]) <= float(data[i-1][3]) and float(x[3]) <= float(data[i-2][3]) and float(x[3]) < float(data[i+1][3]) and float(x[3]) < float(data[i+2][3]) and float(x[3]) < price:
            pivots.append(float(x[3]))
    pivots = sorted((x for x in pivots if x > price), reverse=False) if long else sorted((x for x in pivots if x < price), reverse=True)
    cost = price * 0.0016
    min_target = risk * 1.45 + cost
    structural1 = next((x for x in pivots if abs(x - price) >= min_target), None)
    if pivots and structural1 is None:
        return None, "NO_TARGET_ROOM"
    target1_distance = min(abs(structural1 - price), risk * 2.0) if structural1 is not None else risk * 1.8
    target1 = price + sign * target1_distance
    structural2 = next((x for x in pivots if (x > target1 + 0.15 * atr if long else x < target1 - 0.15 * atr)), None)
    target2_distance = min(abs(structural2 - price), risk * 3.0) if structural2 is not None else risk * 2.8
    target2 = price + sign * max(target1_distance, target2_distance)
    net_rr = (target1_distance - cost) / (risk + cost)
    if net_rr < 1.35:
        return None, "NET_RR_TOO_LOW"
    half = max(0.06 * atr, price * 0.0002)
    return {
        "entry": round(price, 10),
        "entry_zone_low": round(price - half, 10),
        "entry_zone_high": round(price + half, 10),
        "stop_loss": round(stop, 10),
        "take_profit_1": round(target1, 10),
        "take_profit_2": round(target2, 10),
        "risk_percent": round(risk_pct, 3),
        "net_reward_risk": round(net_rr, 3),
        "risk_reward_target_1": round(target1_distance / risk, 3),
        "method": "swing structure + ATR buffer",
    }, "OK"


def _direction(candles: list[list[Any]]) -> str | None:
    if len(candles) < 55:
        return None
    closes = [float(x[4]) for x in candles]
    fast, slow = _ema(closes, 20), _ema(closes, 50)
    return "LONG" if fast > slow else "SHORT" if fast < slow else None


def _relative_strength_score(direction: str, closes: list[float], btc_candles: list[list[Any]] | None) -> int:
    if not btc_candles or len(btc_candles) < 22 or len(closes) < 22:
        return 0
    btc_closes = [float(x[4]) for x in btc_candles[-22:]]
    if closes[-22] <= 0 or btc_closes[0] <= 0:
        return 0
    symbol_move = (closes[-1] / closes[-22] - 1.0) * 100.0
    btc_move = (btc_closes[-1] / btc_closes[0] - 1.0) * 100.0
    relative_move = symbol_move - btc_move
    if direction == "LONG":
        return 5 if relative_move >= 0.5 else -6 if relative_move <= -0.5 else 0
    return 5 if relative_move <= -0.5 else -6 if relative_move >= 0.5 else 0


def _correlation(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n < 10:
        return 0.0
    x, y = a[-n:], b[-n:]
    mx, my = sum(x) / n, sum(y) / n
    cov = sum((x[i] - mx) * (y[i] - my) for i in range(n))
    vx = sum((v - mx) ** 2 for v in x)
    vy = sum((v - my) ** 2 for v in y)
    denom = sqrt(vx * vy)
    return cov / denom if denom > 0 else 0.0


def analyze_strategy(
    symbol: str,
    frame: str,
    candles: list[list[Any]],
    history: dict[str, list[list[Any]]] | None = None,
    btc_candles: list[list[Any]] | None = None,
    min_score: int = 68,
) -> dict | None:
    """Cloud port of NOVA's five-family regime-first engine.

    Historical order-flow and derivatives are deliberately not synthesized.
    Their unavailable factors remain neutral/penalized rather than being passed.
    """
    if frame not in FRAMES_MS or len(candles) < 120:
        return None
    c = candles
    closes = [float(x[4]) for x in c]
    if any(not isfinite(x) or x <= 0 for x in closes):
        return None
    price = closes[-1]
    atr = _atr(c)
    if atr <= 0:
        return None
    atr_pct = atr / price * 100.0
    ema20, ema50, ema100 = _ema(closes, 20), _ema(closes, 50), _ema(closes, 100)
    rsi, adx = _rsi(closes), _adx(c)
    recent = c[-21:-1]
    range_high = max(float(x[2]) for x in recent)
    range_low = min(float(x[3]) for x in recent)
    path = sum(abs(b - a) for a, b in zip(closes[-21:-1], closes[-20:]))
    efficiency = abs(closes[-1] - closes[-21]) / path if path > 0 else 0.0
    regime = (
        "VOLATILE" if atr_pct >= 3.2 else
        "UPTREND" if adx >= 20 and ema20 > ema50 > ema100 else
        "DOWNTREND" if adx >= 20 and ema20 < ema50 < ema100 else
        "RANGE" if adx < 17 and efficiency < 0.28 else "MIXED"
    )
    if regime == "VOLATILE":
        return None

    last, previous = c[-1], c[-2]
    op, hi, lo, cl, volume = map(float, last[1:6])
    body, candle_range = abs(cl - op), max(hi - lo, 1e-12)
    close_location = (cl - lo) / candle_range
    avg_volume = max(sum(float(x[5]) for x in c[-21:-1]) / 20, 1e-12)
    volume_ratio = volume / avg_volume
    long_trend, short_trend = ema20 > ema50 > ema100, ema20 < ema50 < ema100
    setups: list[dict] = []

    near_ema = abs(cl - ema20) <= 0.55 * atr or abs(lo - ema20) <= 0.35 * atr or abs(hi - ema20) <= 0.35 * atr
    if long_trend and near_ema and cl > op and close_location >= 0.62:
        complete = float(previous[4]) <= ema20 + 0.15 * atr and cl > ema20 and volume_ratio >= 0.85
        setups.append({"direction":"LONG","strategy":"Trend Pullback","complete":complete,"base":70})
    if short_trend and near_ema and cl < op and close_location <= 0.38:
        complete = float(previous[4]) >= ema20 - 0.15 * atr and cl < ema20 and volume_ratio >= 0.85
        setups.append({"direction":"SHORT","strategy":"Trend Pullback","complete":complete,"base":70})

    prior = c[-26:-1]
    prior_high = max(float(x[2]) for x in prior[:-3])
    prior_low = min(float(x[3]) for x in prior[:-3])
    recent_break_up = any(float(x[4]) > prior_high + 0.05 * atr for x in c[-4:-1])
    recent_break_down = any(float(x[4]) < prior_low - 0.05 * atr for x in c[-4:-1])
    if recent_break_up and abs(lo - prior_high) <= 0.45 * atr and cl > prior_high and cl > op:
        setups.append({"direction":"LONG","strategy":"Breakout Retest","complete":volume_ratio >= 0.9 and close_location >= 0.55,"base":73})
    if recent_break_down and abs(hi - prior_low) <= 0.45 * atr and cl < prior_low and cl < op:
        setups.append({"direction":"SHORT","strategy":"Breakout Retest","complete":volume_ratio >= 0.9 and close_location <= 0.45,"base":73})

    sweep_low = lo < range_low - 0.04 * atr and cl > range_low and cl > op and close_location >= 0.62
    sweep_high = hi > range_high + 0.04 * atr and cl < range_high and cl < op and close_location <= 0.38
    if sweep_low: setups.append({"direction":"LONG","strategy":"Liquidity Sweep Reversal","complete":volume_ratio >= 0.8,"base":72})
    if sweep_high: setups.append({"direction":"SHORT","strategy":"Liquidity Sweep Reversal","complete":volume_ratio >= 0.8,"base":72})

    range_width = max(range_high - range_low, atr)
    if regime == "RANGE" and lo <= range_low + 0.18 * range_width and cl > op and close_location >= 0.62 and rsi <= 43:
        setups.append({"direction":"LONG","strategy":"Range Mean Reversion","complete":volume_ratio >= 0.75,"base":68})
    if regime == "RANGE" and hi >= range_high - 0.18 * range_width and cl < op and close_location <= 0.38 and rsi >= 57:
        setups.append({"direction":"SHORT","strategy":"Range Mean Reversion","complete":volume_ratio >= 0.75,"base":68})

    if long_trend and body >= 0.65 * atr and volume_ratio >= 1.35 and close_location >= 0.78 and cl - ema20 <= 1.65 * atr:
        setups.append({"direction":"LONG","strategy":"Momentum Continuation","complete":True,"base":71})
    if short_trend and body >= 0.65 * atr and volume_ratio >= 1.35 and close_location <= 0.22 and ema20 - cl <= 1.65 * atr:
        setups.append({"direction":"SHORT","strategy":"Momentum Continuation","complete":True,"base":71})
    if not setups:
        return None

    higher_frames = {"5m":["15m","1h"],"15m":["1h","4h"],"1h":["4h"],"4h":[]}[frame]
    history = history or {}
    candidates = []
    for setup in setups:
        plan, reject = _entry_plan(setup["direction"], c)
        bonus = -35 if plan is None else 20 if plan["net_reward_risk"] >= 1.8 else 14 if plan["net_reward_risk"] >= 1.35 else -15
        candidates.append((setup["base"] + (8 if setup["complete"] else 0) + bonus, setup, plan, reject))
    _, setup, plan, plan_rejection = max(candidates, key=lambda x: x[0])
    direction = setup["direction"]
    higher = [_direction(history[tf]) for tf in higher_frames if tf in history and _direction(history[tf])]
    mtf_conflict = higher.count("LONG" if direction == "SHORT" else "SHORT") >= (2 if len(higher_frames) > 1 else 1)
    mtf_aligned = bool(higher) and all(x == direction for x in higher)

    btc_move = 0.0
    btc_conflict = False
    if btc_candles and len(btc_candles) >= 22 and "BTC" not in symbol.upper():
        btc_closes = [float(x[4]) for x in btc_candles[-22:]]
        btc_move = (btc_closes[-1] / btc_closes[0] - 1.0) * 100.0 if btc_closes[0] > 0 else 0.0
        own_returns = [b / a - 1.0 for a, b in zip(closes[-22:], closes[-21:])]
        btc_returns = [b / a - 1.0 for a, b in zip(btc_closes[:-1], btc_closes[1:])]
        btc_conflict = _correlation(own_returns, btc_returns) >= 0.45 and (
            (direction == "LONG" and btc_move < -1.2) or (direction == "SHORT" and btc_move > 1.2)
        )

    risk_pct = plan["risk_percent"] if plan else 999.0
    net_rr = plan["net_reward_risk"] if plan else 0.0
    factors = {
        "regime": 8 if ((setup["strategy"] == "Range Mean Reversion" and regime == "RANGE") or (setup["strategy"] != "Range Mean Reversion" and regime != "RANGE")) else -8,
        "structure_pattern": 16 if setup["complete"] else 7,
        "trend_momentum": 8 if ((direction == "LONG" and long_trend) or (direction == "SHORT" and short_trend)) else 4 if setup["strategy"] == "Range Mean Reversion" else 0,
        "volume": 6 if volume_ratio >= 1.5 else 4 if volume_ratio >= 1.0 else 0,
        "higher_timeframe": 8 if mtf_aligned else -10 if mtf_conflict else 0,
        "btc_context": -10 if btc_conflict else 4,
        "order_flow": -2,  # unavailable in historical snapshots; never fabricate a pass
        "derivatives": 0,  # unavailable in historical snapshots; never fabricate a pass
        "execution": 0,   # no historical order-book spread snapshot
        "risk_plan": -20 if plan is None else 10 if net_rr >= 1.8 else 4 if net_rr >= 1.4 else -10,
        "volatility": -8 if atr_pct > 2.4 else -4 if atr_pct < 0.15 else 4,
    }
    factors["relative_strength"] = _relative_strength_score(direction, closes, btc_candles)
    score = max(0, min(100, 15 + sum(factors.values())))
    risk_ok = plan is not None and risk_pct <= 3.0 and net_rr >= 1.35
    confirmed = bool(setup["complete"] and not mtf_conflict and not btc_conflict and risk_ok and score >= min_score)
    return {
        "symbol": symbol, "timeframe": frame, "direction": direction,
        "strategy": setup["strategy"], "regime": regime,
        "signal_state": "CONFIRMED" if confirmed else "WAITING",
        "confirmed": confirmed, "quality_score": score,
        "quality_components": factors, "probability": None,
        "probability_status": "NOT_CALIBRATED",
        "entry_plan": plan, "entry_plan_rejection": None if plan else plan_rejection,
        "pattern_complete": bool(setup["complete"]),
        "higher_timeframe_directions": higher,
        "btc_context_move_pct": round(btc_move, 3),
        "reason": "Cloud five-family strategy candidate; historical order flow, spread and derivatives were unavailable and were not imputed.",
        "indicators": {"ema20": round(ema20, 10), "ema50": round(ema50, 10), "ema100": round(ema100, 10), "rsi14": round(rsi, 2), "adx14": round(adx, 2), "atr14": round(atr, 10), "atr_percent": round(atr_pct, 3), "volume_ratio": round(volume_ratio, 3)},
        "candle_open_time": int(last[0]),
        "candle_close_time": int(last[0]) + FRAMES_MS[frame],
    }
