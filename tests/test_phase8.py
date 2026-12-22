"""Phase 8 exit-criteria tests (stdlib unittest)."""
from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from src import orchestrator, pipeline
from src.adapters import audit, email, notes
from src.gateway import Gateway
from src.phase1 import load_config
from src.ui import cli

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
REAL_PREVIEW = ROOT / "artifacts/runs/run_20261221_175315_ee64/preview.json"
REAL_RUN_DIR = ROOT / "artifacts/runs/run_20261221_175315_ee64"


class Phase8PipelineTests(unittest.TestCase):
    def test_generate_creates_preview_and_prints_run_id(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            store_dir = base / "store"
            run_root = base / "artifacts" / "runs"

            def fake_run_dir(run_id: str):
                path = run_root / run_id
                path.mkdir(parents=True, exist_ok=True)
                return path

            with (
                patch.object(audit, "AUDIT", store_dir / "audit.jsonl"),
                patch.object(pipeline.artifacts, "run_dir", side_effect=fake_run_dir),
                patch.dict("os.environ", {"GROWW_RUNTIME_DIR": str(base)}, clear=False),
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = pipeline.main(
                        [
                            "--config",
                            str(ROOT / "config.yaml"),
                            "--csv",
                            str(ROOT / "groww_reviews.csv"),
                            "--today",
                            "2026-12-21",
                        ]
                    )
                out = buf.getvalue()

            self.assertEqual(code, 0)
            self.assertIn("Run id:", out)
            self.assertIn("Validation:       PASS", out)
            self.assertIn("exact payloads", out)

            run_dirs = list(run_root.glob("run_*"))
            self.assertEqual(len(run_dirs), 1)
            run_dir = run_dirs[0]
            self.assertTrue((run_dir / "preview.json").is_file())
            self.assertTrue((run_dir / "manifest.json").is_file())
            self.assertFalse((store_dir / "notes.jsonl").exists())
            self.assertFalse((store_dir / "drafts.jsonl").exists())

            preview = json.loads((run_dir / "preview.json").read_text(encoding="utf-8"))
            self.assertEqual(preview["artifact_version"], 1)
            self.assertEqual(len(preview["doc_payload"]), 6)


class Phase8CliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.run_dir = base / "run"
        shutil.copytree(REAL_RUN_DIR, self.run_dir)

        self.run_id = f"run_test_{self._testMethodName}"
        preview = json.loads((self.run_dir / "preview.json").read_text(encoding="utf-8"))
        preview["run_id"] = self.run_id
        (self.run_dir / "preview.json").write_text(
            json.dumps(preview, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        self.preview = preview

        self.store_dir = base / "store"
        self._patches = [
            patch.object(cli, "resolve_run_dir", return_value=self.run_dir),
            patch.object(orchestrator, "resolve_run_dir", return_value=self.run_dir),
            patch.object(audit, "AUDIT", self.store_dir / "audit.jsonl"),
            patch.object(notes, "NOTES", self.store_dir / "notes.jsonl"),
            patch.object(email, "DRAFTS", self.store_dir / "drafts.jsonl"),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def test_reject_path_leaves_stores_byte_identical(self):
        gateway = Gateway(CFG)
        gateway.prepare(self.run_id, 1)
        outputs = []
        inputs = iter(["reject", "wrong fee", "reviewer@example.com"])

        result = cli.approve_loop(
            self.run_id,
            self.preview,
            gateway,
            CFG,
            version=1,
            config_path=ROOT / "config.yaml",
            csv_path=ROOT / "groww_reviews.csv",
            input_fn=lambda _="": next(inputs),
            output_fn=outputs.append,
        )

        self.assertEqual(result, {"status": "rejected"})
        self.assertFalse((self.store_dir / "notes.jsonl").exists())
        self.assertFalse((self.store_dir / "drafts.jsonl").exists())
        self.assertTrue(any("no writes occurred" in str(line).lower() for line in outputs))

    def test_approve_path_prints_ids_and_writes_one_each(self):
        gateway = Gateway(CFG)
        gateway.prepare(self.run_id, 1)
        outputs = []
        inputs = iter(["approve", "reviewer@example.com"])

        result = cli.approve_loop(
            self.run_id,
            self.preview,
            gateway,
            CFG,
            version=1,
            config_path=ROOT / "config.yaml",
            csv_path=ROOT / "groww_reviews.csv",
            input_fn=lambda _="": next(inputs),
            output_fn=outputs.append,
        )

        self.assertTrue(result["notes.append_entry"]["ok"])
        self.assertTrue(result["email.create_draft"]["ok"])
        notes_lines = (self.store_dir / "notes.jsonl").read_text(encoding="utf-8").splitlines()
        draft_lines = (self.store_dir / "drafts.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(notes_lines), 1)
        self.assertEqual(len(draft_lines), 1)
        joined = "\n".join(str(x) for x in outputs)
        self.assertIn("doc_", joined)
        self.assertIn("dr_", joined)

    def test_cli_requires_decision_before_action(self):
        gateway = Gateway(CFG)
        gateway.prepare(self.run_id, 1)
        outputs = []
        inputs = iter(["", "quit"])

        result = cli.approve_loop(
            self.run_id,
            self.preview,
            gateway,
            CFG,
            version=1,
            config_path=ROOT / "config.yaml",
            csv_path=ROOT / "groww_reviews.csv",
            input_fn=lambda _="": next(inputs),
            output_fn=outputs.append,
        )

        self.assertIsNone(result)
        self.assertFalse((self.store_dir / "notes.jsonl").exists())
        self.assertFalse((self.store_dir / "drafts.jsonl").exists())
        self.assertTrue(any("Decision required" in str(line) for line in outputs))


if __name__ == "__main__":
    unittest.main()
