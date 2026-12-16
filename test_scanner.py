import unittest
from scanner import is_crypto_contract

class ContractUniverseTests(unittest.TestCase):
    def test_accepts_crypto_perpetual(self):
        self.assertTrue(is_crypto_contract({
            "symbol": "BTC-SWAP-USDT", "status": "TRADING",
            "underlying": "BTC", "quoteAsset": "USDT", "categories": ["Mainstream"]
        }))

    def test_rejects_tradfi_stock(self):
        self.assertFalse(is_crypto_contract({
            "symbol": "NVDA-SWAP-USDT", "status": "TRADING",
            "underlying": "NVDA", "quoteAsset": "USDT", "categories": ["New", "TradFi"]
        }))

    def test_rejects_tradfi_commodity(self):
        self.assertFalse(is_crypto_contract({
            "symbol": "XAU-SWAP-USDT", "status": "TRADING",
            "underlying": "XAU", "quoteAsset": "USDT", "categories": ["TradFi", "Commodities"]
        }))

    def test_rejects_missing_underlying(self):
        self.assertFalse(is_crypto_contract({
            "symbol": "BTC-SWAP-USDT", "status": "TRADING", "quoteAsset": "USDT"
        }))

    def test_rejects_non_trading_contract(self):
        self.assertFalse(is_crypto_contract({
            "symbol": "BTC-SWAP-USDT", "status": "OFFLINE",
            "underlying": "BTC", "quoteAsset": "USDT"
        }))

if __name__ == "__main__":
    unittest.main()
