"""Phase 4 exit-criteria tests (stdlib unittest; also discoverable by pytest)."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from src.phase1 import load_config
from src.phase2 import run_phase2
from src.phase3 import run_phase3
from src.phase4 import build_artifacts, run_phase4
from src.validators import validate_all

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
RUN_ID = "run_test_phase4"


class Phase4ValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_id, cls.insights, _, _ = run_phase2(
            ROOT / "groww_reviews.csv", ROOT / "config.yaml", run_id=RUN_ID
        )
        cls.run_dir, _ = run_phase3(RUN_ID, ROOT / "config.yaml", "2026-12-21")
        cls.run_dir, cls.report, cls.artifacts = run_phase4(
            RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv"
        )
        from src.phase1 import run_phase1

        cls.rows, _, _ = run_phase1(ROOT / "groww_reviews.csv", ROOT / "config.yaml")

    def validate(self, artifacts: dict):
        return validate_all(artifacts, CFG, self.rows)

    def test_valid_run_passes_and_blocks_preview(self):
        self.assertTrue(self.report.ok, self.report.errors)
        self.assertEqual(self.report.errors, [])
        self.assertTrue(any("IMP-06" in w for w in self.report.warnings))
        result = json.loads((self.run_dir / "validation_result.json").read_text(encoding="utf-8"))
        self.assertTrue(result["ok"])
        self.assertTrue(result["preview_allowed"])
        self.assertFalse((self.run_dir / "preview.json").exists())
        self.assertFalse((self.run_dir / "validation_failed.json").exists())
        self.assertEqual(
            set(result["doc_payload_keys"]),
            {
                "date", "top_themes", "weekly_pulse", "identified_fee_issue",
                "explanation_bullets", "source_links",
            },
        )

    def test_extra_doc_payload_key_produces_error(self):
        bad = copy.deepcopy(self.artifacts)
        bad["doc_payload"]["unexpected"] = "x"
        self.assertIn("doc payload keys differ from required six", self.validate(bad).errors)

    def test_paraphrased_quote_produces_mismatch_error(self):
        bad = copy.deepcopy(self.artifacts)
        bad["insights"]["quotes"][0]["text"] += " extra words"
        errors = self.validate(bad).errors
        self.assertTrue(any(e.startswith("quote mismatch:") for e in errors), errors)

    def test_251_word_pulse_produces_error(self):
        bad = copy.deepcopy(self.artifacts)
        bad["pulse"]["text"] = "word " * 251
        self.assertIn("pulse > 250 words", self.validate(bad).errors)

    def test_non_allowlisted_url_produces_error(self):
        bad = copy.deepcopy(self.artifacts)
        bad["explainer"]["source_links"] = ["https://evil.example/fee"]
        bad["explainer"]["flag"] = None
        self.assertIn("non-allowlisted URL", self.validate(bad).errors)

    def test_verification_flag_is_warning_not_error(self):
        bad = copy.deepcopy(self.artifacts)
        bad["explainer"]["source_links"] = ["https://groww.in/pricing"]
        bad["explainer"]["flag"] = "needs_source_verification"
        report = self.validate(bad)
        self.assertNotIn("fewer than 2 links without verification flag", report.errors)
        self.assertTrue(any("IMP-06" in w for w in report.warnings))

    def test_auto_send_true_produces_error(self):
        bad = copy.deepcopy(self.artifacts)
        bad["email_payload"]["auto_send"] = True
        self.assertIn("auto_send must be false", self.validate(bad).errors)

    def test_unresolvable_fee_evidence_produces_error(self):
        bad = copy.deepcopy(self.artifacts)
        bad["insights"]["fee_issue"]["example_quote_ids"] = ["does_not_exist"]
        self.assertIn("fee issue not evidence-backed", self.validate(bad).errors)

    def test_phase4_does_not_write_to_store(self):
        store = ROOT / "store"
        before = sorted(p.name for p in store.iterdir()) if store.exists() else []
        run_phase4(RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv")
        after = sorted(p.name for p in store.iterdir()) if store.exists() else []
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
