import unittest

from scanner import (
    extract_market_universe,
    is_crypto_contract,
    is_fresh_candle,
    normalize_closed_klines,
    parse_quote_volume,
)

COINS = {"BTC", "ETH", "SOL"}


class ToobitContractTests(unittest.TestCase):
    def test_extracts_only_verified_usdt_crypto_perpetuals(self):
        info = {
            "contracts": [
                {"symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC","quoteAsset":"USDT","categories":["New","TradFi"]},
                {"symbol":"XAU-SWAP-USDT","status":"TRADING","underlying":"XAU","quoteAsset":"USDT","categories":["New","TradFi"]},
                {"symbol":"BTC-SWAP","status":"TRADING","underlying":"BTC","quoteAsset":"USDT"},
            ],
            "coins": [{"coinId":"BTC"},{"coinId":"ETH"}],
        }
        self.assertEqual(extract_market_universe(info), ["BTC-SWAP-USDT"])

    def test_missing_coin_registry_fails_closed(self):
        with self.assertRaises(RuntimeError):
            extract_market_universe({"contracts":[{"symbol":"BTC-SWAP-USDT"}],"coins":[]})

    def test_crypto_contract_requires_trading_status_underlying_and_usdt(self):
        self.assertTrue(is_crypto_contract({
            "symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC",
            "quoteAsset":"USDT","categories":["New","TradFi"]
        }, COINS))
        self.assertFalse(is_crypto_contract({
            "symbol":"BTC-SWAP-USDT","status":"OFFLINE","underlying":"BTC","quoteAsset":"USDT"
        }, COINS))
        self.assertFalse(is_crypto_contract({
            "symbol":"XAU-SWAP-USDT","status":"TRADING","underlying":"XAU","quoteAsset":"USDT"
        }, COINS))

    def test_explicit_non_crypto_categories_are_excluded(self):
        for category in ("Stocks","Equities","Commodities","Forex","Indices"):
            self.assertFalse(is_crypto_contract({
                "symbol":"BTC-SWAP-USDT","status":"TRADING","underlying":"BTC",
                "quoteAsset":"USDT","categories":[category]
            }, COINS))

    def test_quote_volume_parses_ticker_array(self):
        self.assertEqual(
            parse_quote_volume([{"s":"BTC-SWAP-USDT","qv":"123.45"},{"s":"ETH-SWAP-USDT","qv":"67"}]),
            {"BTC-SWAP-USDT":123.45,"ETH-SWAP-USDT":67.0},
        )


class CandleDataTests(unittest.TestCase):
    def test_only_closed_candles_are_kept_and_sorted(self):
        now = 1_800_000
        payload = [
            [1_500_000,"100","102","99","101","12"],
            [1_200_000,"98","101","97","100","10"],
            [1_800_000,"101","103","100","102","9"], # forming at now
        ]
        result = normalize_closed_klines(payload, "5m", now)
        self.assertEqual([x[0] for x in result], [1_200_000,1_500_000])

    def test_invalid_ohlc_rows_are_dropped(self):
        payload = [[1_500_000,"100","98","99","101","12"]]
        self.assertEqual(normalize_closed_klines(payload, "5m", 2_000_000), [])

    def test_rejects_stale_candle(self):
        self.assertFalse(is_fresh_candle(1_000_000, 1_780_000, 300_000))

    def test_accepts_fresh_closed_candle(self):
        self.assertTrue(is_fresh_candle(1_000_000, 1_660_000, 300_000))

    def test_rejects_future_candle(self):
        self.assertFalse(is_fresh_candle(1_100_000, 1_000_000, 300_000))


if __name__ == "__main__":
    unittest.main()
