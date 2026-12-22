"""Phase 3 exit-criteria tests (stdlib unittest; also discoverable by pytest)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from src.explainer import BANNED_TONE_WORDS, choose_links, generate_explainer
from src.llm import LLMClient
from src.phase1 import load_config
from src.phase2 import run_phase2
from src.phase3 import run_phase3
from src.pulse import LABELS, count_words, generate_pulse

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
RUN_ID = "run_test_phase3"
RUN_DATE = "2026-12-21"


class Phase3GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_id, cls.insights, _, _ = run_phase2(
            ROOT / "groww_reviews.csv", ROOT / "config.yaml", run_id=RUN_ID
        )
        cls.run_dir, cls.outputs = run_phase3(RUN_ID, ROOT / "config.yaml", RUN_DATE)
        cls.pulse_text = (cls.run_dir / "pulse.md").read_text(encoding="utf-8")
        cls.expl_text = (cls.run_dir / "explainer.md").read_text(encoding="utf-8")

    def test_count_words_excludes_heading_and_bold_label(self):
        self.assertEqual(count_words("# Heading\n**Summary of top themes:**\none two three\n"), 3)

    def test_pulse_has_four_ordered_sections_and_verbatim_quotes(self):
        self.assertLessEqual(count_words(self.pulse_text), CFG["max_pulse_words"])
        positions = [self.pulse_text.index(label) for label in LABELS]
        self.assertEqual(positions, sorted(positions))
        for q in self.insights["quotes"]:
            self.assertIn(q["text"], self.pulse_text)
            self.assertIn(q["source"], self.pulse_text)
            self.assertIn(q["date"], self.pulse_text)
            self.assertIn(q["review_id"], self.pulse_text)

    def test_explainer_bullets_last_checked_and_official_links(self):
        bullets = [l for l in self.expl_text.splitlines() if l.startswith("- ")]
        self.assertTrue(1 <= len(bullets) <= CFG["max_explainer_bullets"])
        self.assertIn(f"Last checked: {RUN_DATE}", self.expl_text)
        self.assertEqual(
            len(self.outputs["source_links"]), CFG["source_links_count"]
        )
        self.assertTrue(set(self.outputs["source_links"]).issubset(CFG["official_sources"]))
        lowered = self.expl_text.lower()
        for bad in BANNED_TONE_WORDS:
            self.assertNotIn(bad, lowered)
        self.assertEqual(self.outputs["verification_flag"], "needs_source_verification")

    def test_fee_issue_label_is_derived(self):
        self.assertIn("brokerage", self.outputs["identified_fee_issue"].lower())

    def test_no_fee_issue_skips_explainer(self):
        text, flag = generate_explainer(
            {"status": "none_detected"}, [], RUN_DATE, CFG, LLMClient(CFG)
        )
        self.assertEqual(text, "")
        self.assertTrue(flag.startswith("skipped"))

    def test_choose_links_prefers_fee_specific_official_sources(self):
        verified = ["https://groww.in/pricing", "https://www.sebi.gov.in/"]
        chosen, flag = choose_links(CFG, "brokerage", verified)
        self.assertEqual(chosen, verified)
        self.assertIsNone(flag)

    def test_oversized_observation_trims_without_dropping_quotes(self):
        with patch("src.pulse.derive_observation", return_value="word " * 400):
            text = generate_pulse(self.insights, self.insights["window"], 250, LLMClient(CFG))
        self.assertLessEqual(count_words(text), 250)
        for q in self.insights["quotes"]:
            self.assertIn(q["text"], text)
        for label in LABELS:
            self.assertIn(label, text)

    def test_phase3_does_not_write_to_store(self):
        store = ROOT / "store"
        before = sorted(p.name for p in store.iterdir()) if store.exists() else []
        run_phase3(RUN_ID, ROOT / "config.yaml", RUN_DATE)
        after = sorted(p.name for p in store.iterdir()) if store.exists() else []
        self.assertEqual(before, after)

    def test_artifacts_persisted(self):
        for name in ("pulse.md", "explainer.md", "link_checks.json", "outputs.json"):
            self.assertTrue((self.run_dir / name).exists(), name)
        self.assertTrue(
            json.loads((self.run_dir / "outputs.json").read_text(encoding="utf-8"))["run_id"]
            == RUN_ID
        )


if __name__ == "__main__":
    unittest.main()
