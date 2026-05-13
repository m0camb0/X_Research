from __future__ import annotations

import unittest

from backend.asset_extraction import extract_cashtags
from backend.thesis_contract import parse_thesis_payload
from scripts.service_manager import service_definitions


class AssetExtractionTests(unittest.TestCase):
    def test_hyphen_suffix_stops_symbol(self) -> None:
        mentions = extract_cashtags("$LUNR-type $BRK.A $SIVE.")
        self.assertEqual([mention.symbol for mention in mentions], ["LUNR", "BRK.A", "SIVE"])

    def test_deduplicates_symbols(self) -> None:
        mentions = extract_cashtags("$SIVE $sive")
        self.assertEqual([mention.symbol for mention in mentions], ["SIVE"])


class ThesisContractTests(unittest.TestCase):
    def test_validates_structured_payload(self) -> None:
        draft = parse_thesis_payload(
            {
                "stance": "bullish",
                "summary": "Evidence suggests a bullish thesis.",
                "key_claims": ["claim"],
                "catalysts": [],
                "risks": [],
                "valuation_logic": "",
                "open_questions": [],
                "evidence_post_ids": ["1"],
                "contradiction_post_ids": [],
            }
        )
        self.assertEqual(draft.stance, "bullish")
        self.assertEqual(draft.evidence_post_ids, ["1"])

    def test_rejects_bad_stance(self) -> None:
        with self.assertRaises(ValueError):
            parse_thesis_payload({"stance": "excited", "summary": "Nope."})


class ServiceManagerTests(unittest.TestCase):
    def test_expected_services_exist(self) -> None:
        services = service_definitions()
        self.assertIn("dashboard_server", services)
        self.assertIn("x_poll_loop", services)
        self.assertIn("asset_resolution_loop", services)
        self.assertIn("market_price_loop", services)
        self.assertIn("thesis_update_loop", services)


if __name__ == "__main__":
    unittest.main()
