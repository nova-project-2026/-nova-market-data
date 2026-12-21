import unittest

from strategy_engine import FRAMES_MS, STRATEGY_FAMILIES, _entry_plan, _relative_strength_score, analyze_strategy


def trend_bars(count=150):
    bars = []
    price = 100.0
    for i in range(count):
        open_price = price
        close = price + 0.04
        high = close + 0.12
        low = open_price - 0.12
        volume = 1000.0
        if i == count - 1:
            close = price + 0.32
            high = close + 0.05
            low = price - 0.05
            volume = 2200.0
        bars.append([i * 300000, open_price, high, low, close, volume])
        price = close
    return bars


class StrategyEngineTests(unittest.TestCase):
    def test_supports_all_required_timeframes(self):
        self.assertEqual(set(FRAMES_MS), {"5m", "15m", "1h", "4h"})

    def test_contains_all_five_strategy_families(self):
        self.assertEqual(len(STRATEGY_FAMILIES), 5)
        self.assertIn("Trend Pullback", STRATEGY_FAMILIES)
        self.assertIn("Breakout Retest", STRATEGY_FAMILIES)
        self.assertIn("Liquidity Sweep Reversal", STRATEGY_FAMILIES)
        self.assertIn("Range Mean Reversion", STRATEGY_FAMILIES)
        self.assertIn("Momentum Continuation", STRATEGY_FAMILIES)

    def test_rejects_insufficient_history(self):
        self.assertIsNone(analyze_strategy("BTC-SWAP-USDT", "5m", trend_bars(80)))

    def test_entry_plan_has_structural_stop_and_targets(self):
        plan, rejection = _entry_plan("LONG", trend_bars())
        self.assertEqual(rejection, "OK")
        self.assertIsNotNone(plan)
        self.assertLess(plan["stop_loss"], plan["entry"])
        self.assertGreater(plan["take_profit_1"], plan["entry"])
        self.assertGreater(plan["take_profit_2"], plan["take_profit_1"])
        self.assertGreaterEqual(plan["net_reward_risk"], 1.35)
        self.assertLessEqual(plan["risk_percent"], 3.0)


    def test_relative_strength_matches_directional_context(self):
        closes = [100.0 + i * (2.0 / 21.0) for i in range(22)]
        btc = [[i, 1.0, 1.0, 1.0, 100.0 + i * (1.0 / 21.0), 1.0] for i in range(22)]
        self.assertEqual(_relative_strength_score("LONG", closes, btc), 5)
        self.assertEqual(_relative_strength_score("SHORT", closes, btc), -6)

    def test_relative_strength_is_neutral_without_enough_btc_history(self):
        closes = [100.0 + i for i in range(22)]
        self.assertEqual(_relative_strength_score("LONG", closes, None), 0)
        self.assertEqual(_relative_strength_score("SHORT", closes, []), 0)

    def test_historical_data_does_not_fabricate_flow_or_derivatives(self):
        result = analyze_strategy("ETH-SWAP-USDT", "15m", trend_bars())
        if result is not None:
            self.assertIsNone(result["probability"])
            self.assertEqual(result["probability_status"], "NOT_CALIBRATED")
            self.assertEqual(result["quality_components"]["order_flow"], -2)
            self.assertEqual(result["quality_components"]["derivatives"], 0)
            self.assertIn(result["signal_state"], {"CONFIRMED", "WAITING"})


if __name__ == "__main__":
    unittest.main()
