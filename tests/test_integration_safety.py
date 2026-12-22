"""Phase 9 integration/safety/reproducibility tests."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import orchestrator, pipeline
from src.adapters import audit, email, notes
from src.gateway import GateDenied, Gateway
from src.phase1 import load_config
from src.phase2 import run_phase2

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
REAL_PREVIEW = ROOT / "artifacts/runs/run_20261221_175315_ee64/preview.json"


class IntegrationSafetyTests(unittest.TestCase):
    def test_full_generate_then_approve_writes_exactly_one_each(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            store = base / "store"
            run_root = base / "artifacts" / "runs"

            def fake_run_dir(run_id: str):
                path = run_root / run_id
                path.mkdir(parents=True, exist_ok=True)
                return path

            with (
                patch.object(audit, "AUDIT", store / "audit.jsonl"),
                patch.object(notes, "NOTES", store / "notes.jsonl"),
                patch.object(email, "DRAFTS", store / "drafts.jsonl"),
                patch.object(pipeline.artifacts, "run_dir", side_effect=fake_run_dir),
                patch.dict("os.environ", {"GROWW_RUNTIME_DIR": str(base)}, clear=False),
            ):
                run_id, preview, report = pipeline.generate(
                    CFG, ROOT / "groww_reviews.csv", today=__import__("datetime").date(2026, 12, 21)
                )
                self.assertTrue(report.ok)
                self.assertIsNotNone(preview)

                gateway = Gateway(CFG)
                gateway.mark(run_id, "AWAITING_APPROVAL")
                token = gateway.request_approval(run_id, 1, "reviewer@example.com")
                with patch.object(orchestrator, "resolve_run_dir", return_value=run_root / run_id):
                    results = orchestrator.commit(run_id, 1, token, gateway)

            self.assertTrue(all(r["ok"] for r in results.values()))
            note = json.loads((store / "notes.jsonl").read_text(encoding="utf-8").strip())
            draft = json.loads((store / "drafts.jsonl").read_text(encoding="utf-8").strip())
            self.assertEqual(
                set(note) - {"entry_id", "logged_at"},
                {
                    "date",
                    "top_themes",
                    "weekly_pulse",
                    "identified_fee_issue",
                    "explanation_bullets",
                    "source_links",
                },
            )
            self.assertEqual(draft["status"], "draft")
            self.assertTrue(
                draft["subject"].startswith("Weekly Product Pulse + Customer Clarification — ")
            )

    def test_same_seed_produces_identical_insights_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)

            def run_for(run_id: str):
                run_dir = base / run_id
                run_dir.mkdir(parents=True, exist_ok=True)
                with patch.object(pipeline.artifacts, "run_dir", return_value=run_dir):
                    _, insights, _details, path = run_phase2(
                        ROOT / "groww_reviews.csv",
                        ROOT / "config.yaml",
                        today="2026-12-21",
                        run_id=run_id,
                    )
                return json.loads(path.read_text(encoding="utf-8"))

            a = run_for("run_a")
            b = run_for("run_b")
            for key in ("top_3", "themes", "quotes", "fee_issue", "total_reviews", "substantive_reviews"):
                self.assertEqual(a[key], b[key], key)

    def test_out_of_scope_capability_is_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            audit_path = Path(td) / "store" / "audit.jsonl"
            with patch.object(audit, "AUDIT", audit_path):
                gw = Gateway(CFG)
                gw.mark("r1", "AWAITING_APPROVAL")
                token = gw.request_approval("r1", 1, "reviewer@example.com")
                with self.assertRaises(GateDenied) as ctx:
                    gw.authorize(token, "email.send", "r1", 1)
                self.assertEqual(str(ctx.exception), "out of scope")
                blocked = [e for e in audit.read_events("r1") if e["event"] == "tool_blocked"]
                self.assertEqual(blocked[-1]["reason"], "out of scope")


if __name__ == "__main__":
    unittest.main()
