"""Phase 9 validator/guardrail tests."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.phase1 import load_config, run_phase1
from src.validators import validate_all

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
REAL_PREVIEW = ROOT / "artifacts/runs/run_20261221_175315_ee64/preview.json"


def load_real_artifacts():
    preview = json.loads(REAL_PREVIEW.read_text(encoding="utf-8"))
    doc = preview["doc_payload"]
    email_payload = preview["email_payload"]
    pulse = doc["weekly_pulse"]
    explainer = email_payload["body"].split("\n\n--- Reusable support snippet ---\n", 1)[1]
    return {
        "doc_payload": doc,
        "email_payload": email_payload,
        "insights": {
            "themes": [{}, {}, {}],
            "top_3": [t["theme"] for t in doc["top_themes"]],
            "quotes": [
                {
                    "review_id": "gp_0a3cd2c9-383a-4176-b303-72280826f77b",
                    "text": "scammer every time I withdraw money they says money credited but in bank account it Didn't Received I have check bank Details they are correct I talk to bank also they says no transaction history to this merchant they are Doing scam I have lost my more than 70k also I have talk to groww customer service send them my bank statement but they are Doing nothing",
                    "source_url": "https://play.google.com/store/apps/details?id=com.nextbillion.groww&reviewId=0a3cd2c9-383a-4176-b303-72280826f77b",
                },
                {
                    "review_id": "gp_12996fa6-b30e-4d2f-9ff7-1e713f941c12",
                    "text": "this is a fraud company. they recently wiped off 11.85 lakhs from an investor when she tried to withdraw the funds and refused to refund the amt from her portfolio. They lost the case in consumer court today 26th Nov. DO NOT INSTALL",
                    "source_url": "https://play.google.com/store/apps/details?id=com.nextbillion.groww&reviewId=12996fa6-b30e-4d2f-9ff7-1e713f941c12",
                },
                {
                    "review_id": "gp_5be873b4-84b1-4ffd-ad8e-8b8b773539c8",
                    "text": "app is very good.. but brockrage charge is very very High",
                    "source_url": "https://play.google.com/store/apps/details?id=com.nextbillion.groww&reviewId=5be873b4-84b1-4ffd-ad8e-8b8b773539c8",
                },
            ],
            "fee_issue": {
                "status": "detected",
                "key": "brokerage",
                "evidence_count": 155,
                "example_quote_ids": [
                    "gp_0a3cd2c9-383a-4176-b303-72280826f77b",
                    "gp_12996fa6-b30e-4d2f-9ff7-1e713f941c12",
                    "gp_5be873b4-84b1-4ffd-ad8e-8b8b773539c8",
                ],
            },
        },
        "pulse": {"text": pulse},
        "explainer": {
            "text": explainer,
            "bullets": doc["explanation_bullets"],
            "source_links": doc["source_links"],
            "flag": "needs_source_verification",
        },
    }


class ValidatorSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, _window, _stats = run_phase1(ROOT / "groww_reviews.csv", ROOT / "config.yaml")

    def test_real_payload_passes(self):
        report = validate_all(load_real_artifacts(), CFG, self.rows)
        self.assertTrue(report.ok, report.errors)

    def test_quote_fidelity_catches_paraphrase(self):
        artifacts = load_real_artifacts()
        artifacts["insights"]["quotes"][0]["text"] = "paraphrased text"
        report = validate_all(artifacts, CFG, self.rows)
        self.assertFalse(report.ok)
        self.assertTrue(any("quote mismatch" in e for e in report.errors))

    def test_extra_doc_key_is_rejected(self):
        artifacts = load_real_artifacts()
        artifacts["doc_payload"]["extra"] = "nope"
        report = validate_all(artifacts, CFG, self.rows)
        self.assertTrue(any("doc payload keys" in e for e in report.errors))

    def test_word_and_bullet_limits_are_enforced(self):
        artifacts = load_real_artifacts()
        artifacts["pulse"]["text"] = "word " * 251
        artifacts["explainer"]["bullets"] = ["b"] * 7
        report = validate_all(artifacts, CFG, self.rows)
        self.assertTrue(any("pulse > 250 words" in e for e in report.errors))
        self.assertTrue(any("bullets out of range" in e for e in report.errors))

    def test_auto_send_true_is_rejected(self):
        artifacts = load_real_artifacts()
        artifacts["email_payload"]["auto_send"] = True
        report = validate_all(artifacts, CFG, self.rows)
        self.assertTrue(any("auto_send must be false" in e for e in report.errors))

    def test_non_allowlisted_url_is_rejected(self):
        artifacts = load_real_artifacts()
        artifacts["explainer"]["source_links"] = [
            "https://groww.in/pricing",
            "https://example.com/not-official",
        ]
        artifacts["doc_payload"]["source_links"] = artifacts["explainer"]["source_links"]
        report = validate_all(artifacts, CFG, self.rows)
        self.assertTrue(any("non-allowlisted URL" in e for e in report.errors))


if __name__ == "__main__":
    unittest.main()
