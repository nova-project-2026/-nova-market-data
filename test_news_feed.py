import unittest
from news_feed import classify


class NewsFeedClassifierTests(unittest.TestCase):
    def test_high_impact_macro(self):
        item = classify("Federal Reserve announces emergency rate decision", "reuters.com")
        self.assertIsNotNone(item)
        self.assertEqual(item["category"], "ECONOMIC")
        self.assertGreaterEqual(item["impact"], 3)
        self.assertEqual(item["event_type"], "MONETARY_POLICY")
        self.assertIn("CRYPTO", item["asset_tags"])
        self.assertEqual(item["region"], "US")
        self.assertGreaterEqual(item["classification_confidence"], 0.5)

    def test_geopolitical_event(self):
        item = classify("Military strike reported after escalation", "apnews.com")
        self.assertIsNotNone(item)
        self.assertEqual(item["category"], "GEOPOLITICAL")
        self.assertGreaterEqual(item["impact"], 3)
        self.assertEqual(item["event_type"], "GEOPOLITICAL_CONFLICT")
        self.assertIn("CRYPTO", item["asset_tags"])

    def test_crypto_regulation(self):
        item = classify("SEC announces crypto regulation framework", "sec.gov")
        self.assertIsNotNone(item)
        self.assertGreaterEqual(item["impact"], 3)
        self.assertEqual(item["event_type"], "CRYPTO_REGULATION")
        self.assertIn("CRYPTO", item["asset_tags"])

    def test_asset_specific_crypto_news_is_not_broadcast_to_all_assets(self):
        item = classify("Bitcoin ETF rejection by regulator", "reuters.com")
        self.assertIsNotNone(item)
        self.assertIn("BTC", item["asset_tags"])
        self.assertNotIn("CRYPTO", item["asset_tags"])
        self.assertNotIn("ALTCOIN", item["asset_tags"])

    def test_unrelated_headline(self):
        self.assertIsNone(classify("A new smartphone is released", "example.com"))

    def test_historical_war_story_is_not_market_event(self):
        self.assertIsNone(classify("War Crimes in History - museum archive", "example.com"))


if __name__ == "__main__":
    unittest.main()
