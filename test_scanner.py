import unittest
from scanner import is_crypto_contract, is_fresh_candle

COINS={"BTC","ETH","SOL"}

class ContractUniverseTests(unittest.TestCase):
    def test_accepts_latest_closed_candle_after_forming_bar_is_removed(self):
        self.assertTrue(is_fresh_candle(1_000_000, 1_660_000, 300_000))

    def test_rejects_candle_older_than_two_intervals_and_tolerance(self):
        self.assertFalse(is_fresh_candle(1_000_000, 1_780_000, 300_000))

    def test_rejects_future_candle_timestamp(self):
        self.assertFalse(is_fresh_candle(1_100_000, 1_000_000, 300_000))

    def test_accepts_listed_crypto_perpetual(self):
        self.assertTrue(is_crypto_contract({
            "symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC",
            "quoteAsset":"USDT","categories":["New"]
        },COINS))

    def test_rejects_tradfi_stock_not_in_coin_registry(self):
        self.assertFalse(is_crypto_contract({
            "symbol":"NVDA-SWAP-USDT","status":"TRADING","underlying":"NVDA",
            "quoteAsset":"USDT","categories":["New","TradFi"]
        },COINS))

    def test_rejects_tradfi_commodity_not_in_coin_registry(self):
        self.assertFalse(is_crypto_contract({
            "symbol":"XAU-SWAP-USDT","status":"TRADING","underlying":"XAU",
            "quoteAsset":"USDT","categories":["New","TradFi"]
        },COINS))

    def test_rejects_explicit_non_crypto_category(self):
        self.assertFalse(is_crypto_contract({
            "symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC",
            "quoteAsset":"USDT","categories":["Stocks"]
        },COINS))

    def test_rejects_missing_underlying(self):
        self.assertFalse(is_crypto_contract({
            "symbol":"BTC-SWAP-USDT","status":"TRADING","quoteAsset":"USDT"
        },COINS))

    def test_rejects_non_trading_contract(self):
        self.assertFalse(is_crypto_contract({
            "symbol":"BTC-SWAP-USDT","status":"OFFLINE","underlying":"BTC",
            "quoteAsset":"USDT"
        },COINS))

if __name__=="__main__":
    unittest.main()
