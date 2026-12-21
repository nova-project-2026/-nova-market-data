import unittest
from scanner import is_crypto_contract, is_fresh_candle, score_setup, extract_market_universe, parse_quote_volume

COINS = {"BTC", "ETH", "SOL"}


class ToobitPayloadTests(unittest.TestCase):
    def test_extracts_only_verified_usdt_crypto_perpetuals(self):
        info = {
            "contracts": [
                {"symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC","quoteAsset":"USDT","categories":["New","TradFi"]},
                {"symbol":"XAU-SWAP-USDT","status":"TRADING","underlying":"XAU","quoteAsset":"USDT","categories":["TradFi"]},
                {"symbol":"BTC-SWAP","status":"TRADING","underlying":"BTC","quoteAsset":"USDT"}
            ],
            "coins": [{"coinId":"BTC"},{"coinId":"ETH"}]
        }
        self.assertEqual(extract_market_universe(info), ["BTC-SWAP-USDT"])

    def test_missing_coin_registry_fails_closed(self):
        with self.assertRaises(RuntimeError):
            extract_market_universe({"contracts": [{"symbol":"BTC-SWAP-USDT"}], "coins": []})

    def test_quote_volume_parses_ticker_array(self):
        payload = [{"s":"BTC-SWAP-USDT","qv":"123.45"},{"s":"ETH-SWAP-USDT","qv":"67"}]
        self.assertEqual(parse_quote_volume(payload), {"BTC-SWAP-USDT":123.45,"ETH-SWAP-USDT":67.0})

class ContractUniverseTests(unittest.TestCase):
    def test_accepts_latest_closed_candle_after_forming_bar_is_removed(self):
        self.assertTrue(is_fresh_candle(1_000_000, 1_660_000, 300_000))

    def test_rejects_candle_older_than_two_intervals_and_tolerance(self):
        self.assertFalse(is_fresh_candle(1_000_000, 1_780_000, 300_000))

    def test_rejects_future_candle_timestamp(self):
        self.assertFalse(is_fresh_candle(1_100_000, 1_000_000, 300_000))

    def test_accepts_listed_crypto_perpetual(self):
        self.assertTrue(is_crypto_contract({"symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC","quoteAsset":"USDT","categories":["New"]}, COINS))

    def test_rejects_tradfi_stock_not_in_coin_registry(self):
        self.assertFalse(is_crypto_contract({"symbol":"NVDA-SWAP-USDT","status":"TRADING","underlying":"NVDA","quoteAsset":"USDT","categories":["New","TradFi"]}, COINS))

    def test_rejects_tradfi_commodity_not_in_coin_registry(self):
        self.assertFalse(is_crypto_contract({"symbol":"XAU-SWAP-USDT","status":"TRADING","underlying":"XAU","quoteAsset":"USDT","categories":["New","TradFi"]}, COINS))

    def test_rejects_explicit_non_crypto_category(self):
        self.assertFalse(is_crypto_contract({"symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC","quoteAsset":"USDT","categories":["Stocks"]}, COINS))

    def test_rejects_missing_underlying(self):
        self.assertFalse(is_crypto_contract({"symbol":"BTC-SWAP-USDT","status":"TRADING","quoteAsset":"USDT"}, COINS))

    def test_rejects_non_trading_contract(self):
        self.assertFalse(is_crypto_contract({"symbol":"BTC-SWAP-USDT","status":"OFFLINE","underlying":"BTC","quoteAsset":"USDT"}, COINS))

class QualityScoreTests(unittest.TestCase):
    def make_bars(self, direction="up"):
        bars = []
        for i in range(70):
            close = 100 + i * (0.25 if direction == "up" else -0.25)
            open_price = close - 0.12 if direction == "up" else close + 0.12
            bars.append([i * 300000, open_price, close + 0.18, close - 0.18, close, 1000])
        return bars

    def test_quality_score_is_not_saturated_for_marginal_setup(self):
        bars = self.make_bars()
        score, parts = score_setup(bars, "LONG", 115.0, 114.5, 53.0, 1.0)
        self.assertGreaterEqual(score, 0)
        self.assertLess(score, 100)
        self.assertEqual(set(parts), {"ema_alignment", "trend_separation", "momentum", "candle_confirmation", "recent_consistency"})

    def test_quality_score_is_bounded_and_directional(self):
        bars = self.make_bars("up")
        long_score, _ = score_setup(bars, "LONG", 116.0, 114.0, 59.0, 1.0)
        short_score, _ = score_setup(bars, "SHORT", 116.0, 114.0, 59.0, 1.0)
        self.assertGreater(long_score, short_score)
        self.assertLessEqual(long_score, 100)

if __name__ == "__main__":
    unittest.main()
