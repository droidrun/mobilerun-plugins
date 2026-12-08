import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class MarketplaceDisclosureTests(unittest.TestCase):
    def test_openai_readme_and_review_cases_do_not_steer_to_checkout(self):
        readme = (ROOT / "plugins/openai/README.md").read_text()
        self.assertNotIn("https://cloud.mobilerun.ai/billing", readme)

        manifest = json.loads((ROOT / "plugins/openai/plugin.json").read_text())
        cases = manifest["extensions"]["com.openai"]["review"]["test_cases"]
        self.assertEqual(len(cases["positive"]), 5)
        self.assertEqual(len(cases["negative"]), 3)
        texts = " ".join(case["expected_behavior"] for case in cases["negative"])
        self.assertIn("unrelated promotions", texts.lower())
        self.assertIn("upgrade", texts.lower())


    def test_cursor_readme_links_directly_to_privacy_and_terms(self):
        readme = (ROOT / "plugins/cursor/README.md").read_text()
        self.assertIn("https://cloud.mobilerun.ai/legal/privacy-policy", readme)
        self.assertIn("https://cloud.mobilerun.ai/legal/terms-of-service", readme)
