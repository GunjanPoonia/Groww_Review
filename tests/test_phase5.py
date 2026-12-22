"""Phase 5 exit-criteria tests (stdlib unittest; also discoverable by pytest)."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.artifacts import ARTIFACT_VERSION, config_hash
from src.phase1 import load_config
from src.phase2 import run_phase2
from src.phase3 import run_phase3
from src.phase5 import PreviewBlocked, run_phase5
from src.ui.preview import render

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
RUN_ID = "run_test_phase5"
SIX_FILES = (
    "insights.json",
    "pulse.md",
    "explainer.md",
    "preview.json",
    "manifest.json",
    "link_checks.json",
)
EVIDENCE_FILES = ("insights.json", "pulse.md", "explainer.md", "link_checks.json")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Phase5ArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run_phase2(
            ROOT / "groww_reviews.csv", ROOT / "config.yaml", run_id=RUN_ID
        )
        cls.run_dir, _ = run_phase3(RUN_ID, ROOT / "config.yaml", "2026-12-21")
        for name in ("preview.json", "manifest.json", "validation_failed.json"):
            stale = cls.run_dir / name
            if stale.exists():
                stale.unlink()
        cls.run_dir, cls.preview, cls.manifest, cls.report = run_phase5(
            RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv"
        )

    def test_all_six_artifact_files_exist_and_are_nonempty(self):
        for name in SIX_FILES:
            path = self.run_dir / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 0, name)

    def test_preview_has_exact_payload_contract(self):
        self.assertEqual(self.preview["run_id"], RUN_ID)
        self.assertEqual(self.preview["artifact_version"], ARTIFACT_VERSION)
        self.assertEqual(
            set(self.preview["doc_payload"]),
            {
                "date",
                "top_themes",
                "weekly_pulse",
                "identified_fee_issue",
                "explanation_bullets",
                "source_links",
            },
        )
        self.assertEqual(
            set(self.preview["email_payload"]), {"subject", "body", "auto_send"}
        )
        self.assertIs(self.preview["email_payload"]["auto_send"], False)
        self.assertEqual(self.preview["warnings"], self.report.warnings)

    def test_preview_payloads_match_phase4_payloads_exactly(self):
        from src.phase4 import build_artifacts
        from src.phase1 import run_phase1

        rows, _, _ = run_phase1(ROOT / "groww_reviews.csv", ROOT / "config.yaml")
        phase4 = build_artifacts(self.run_dir, CFG, rows)
        self.assertEqual(self.preview["doc_payload"], phase4["doc_payload"])
        self.assertEqual(self.preview["email_payload"], phase4["email_payload"])

    def test_manifest_records_reproducibility_fields(self):
        window = json.loads(
            (self.run_dir / "insights.json").read_text(encoding="utf-8")
        )["window"]
        self.assertEqual(self.manifest.run_id, RUN_ID)
        self.assertEqual(self.manifest.seed, CFG["seed"])
        self.assertEqual(self.manifest.model, "deterministic-local-v1")
        self.assertEqual(
            self.manifest.prompt_versions, CFG["llm"]["prompt_versions"]
        )
        self.assertEqual(self.manifest.config_hash, config_hash(CFG))
        self.assertEqual(self.manifest.window_start, window["window_start"])
        self.assertEqual(self.manifest.window_end, window["window_end"])
        self.assertEqual(self.manifest.observed_start, window["observed_start"])
        self.assertEqual(self.manifest.observed_end, window["observed_end"])
        self.assertEqual(
            self.manifest.total_reviews, window["total_reviews"]
        )
        self.assertEqual(
            self.manifest.substantive_reviews, window["substantive_reviews"]
        )
        self.assertTrue(self.manifest.created_at.endswith("+00:00"))

    def test_config_hash_is_stable_and_sensitive(self):
        self.assertEqual(config_hash(CFG), config_hash(copy.deepcopy(CFG)))
        changed = copy.deepcopy(CFG)
        changed["seed"] += 1
        self.assertNotEqual(config_hash(CFG), config_hash(changed))

    def test_preview_renderer_shows_exact_payload_without_mutating(self):
        original = copy.deepcopy(self.preview)
        text = render(self.preview)
        self.assertEqual(self.preview, original)
        self.assertIn(f"Run id:           {RUN_ID}", text)
        self.assertIn(self.preview["doc_payload"]["weekly_pulse"], text)
        self.assertIn(self.preview["email_payload"]["subject"], text)
        self.assertIn(self.preview["email_payload"]["body"], text)
        for warning in self.preview["warnings"]:
            self.assertIn(warning, text)

    def test_rerun_does_not_rewrite_evidence_files(self):
        before = {name: digest(self.run_dir / name) for name in EVIDENCE_FILES}
        run_phase5(RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv")
        after = {name: digest(self.run_dir / name) for name in EVIDENCE_FILES}
        self.assertEqual(before, after)

    def test_validation_failure_blocks_preview_and_removes_stale_preview(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / RUN_ID
            tmp.mkdir(parents=True)
            for name in EVIDENCE_FILES + ("outputs.json",):
                shutil.copy2(self.run_dir / name, tmp / name)
            outputs = json.loads((tmp / "outputs.json").read_text(encoding="utf-8"))
            outputs["weekly_pulse"] = "word " * 251
            (tmp / "outputs.json").write_text(
                json.dumps(outputs, ensure_ascii=False, sort_keys=True), encoding="utf-8"
            )
            (tmp / "preview.json").write_text("stale", encoding="utf-8")

            with patch("src.phase5.resolve_run_dir", return_value=tmp):
                with self.assertRaises(PreviewBlocked) as ctx:
                    run_phase5(RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv")

            self.assertIn("pulse > 250 words", ctx.exception.report.errors)
            self.assertFalse(ctx.exception.report.ok)
            failed = json.loads((tmp / "validation_failed.json").read_text(encoding="utf-8"))
            self.assertFalse(failed["ok"])
            self.assertFalse(failed["preview_allowed"])
            self.assertIn("pulse > 250 words", failed["errors"])
            self.assertFalse((tmp / "preview.json").exists())

    def test_phase5_does_not_write_to_store(self):
        store = ROOT / "store"
        before = sorted(p.name for p in store.iterdir()) if store.exists() else []
        run_phase5(RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv")
        after = sorted(p.name for p in store.iterdir()) if store.exists() else []
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
