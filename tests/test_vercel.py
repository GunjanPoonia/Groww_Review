"""Vercel-readiness tests: bundled reads, ephemeral writes, API contract."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as vercel_app
from src import orchestrator, paths
from src.adapters import audit
from src.llm import cache_dir

ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "run_20261221_175315_ee64"


def digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


class VercelPathTests(unittest.TestCase):
    def test_local_paths_are_unchanged(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(paths.is_vercel())
            self.assertEqual(
                paths.writable_path("artifacts/runs/x"), ROOT / "artifacts/runs/x"
            )
            self.assertEqual(paths.runtime_root(), ROOT)

    def test_vercel_reads_bundled_artifacts_but_writes_to_runtime(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.dict(
                os.environ,
                {"VERCEL": "1", "GROWW_RUNTIME_DIR": td},
                clear=False,
            ):
                self.assertTrue(paths.is_vercel())
                self.assertEqual(paths.runtime_root(), Path(td))
                self.assertEqual(
                    paths.writable_path("artifacts/runs/x"),
                    Path(td) / "artifacts/runs/x",
                )
                self.assertEqual(paths.runs_root(), ROOT / "artifacts" / "runs")
                self.assertEqual(
                    paths.resolve_run_dir(RUN_ID),
                    ROOT / "artifacts" / "runs" / RUN_ID,
                )
                self.assertEqual(audit_path(), Path(td) / "store" / "audit.jsonl")
                self.assertEqual(
                    cache_dir(), Path(td) / "artifacts" / "llm_cache"
                )


def audit_path() -> Path:
    return audit.audit_path()


class VercelApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.runtime = Path(cls._tmp.name)
        cls._env = patch.dict(
            os.environ,
            {"VERCEL": "1", "GROWW_RUNTIME_DIR": str(cls.runtime)},
            clear=False,
        )
        cls._env.start()
        cls.addClassCleanup(cls._env.stop)
        cls.addClassCleanup(cls._tmp.cleanup)
        cls._audit_patch = patch.object(audit, "AUDIT", None)
        cls._audit_patch.start()
        cls.addClassCleanup(cls._audit_patch.stop)

        cls.client = TestClient(vercel_app.app)
        cls.real_audit = ROOT / "store" / "audit.jsonl"
        cls.real_token = ROOT / "artifacts" / "runs" / RUN_ID / "approval_token.json"
        cls.audit_before = digest(cls.real_audit)
        cls.token_before = digest(cls.real_token)

    def test_health_reports_precomputed_ephemeral_mode(self):
        body = self.client.get("/api/health").json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["vercel"])
        self.assertEqual(body["runtime_root"], str(self.runtime))
        self.assertGreaterEqual(body["bundled_runs"], 1)

    def test_runs_and_exact_preview_are_served_from_bundle(self):
        runs = self.client.get("/api/runs").json()["runs"]
        self.assertIn(RUN_ID, runs)
        expected = json.loads(
            (ROOT / "artifacts" / "runs" / RUN_ID / "preview.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(self.client.get(f"/api/runs/{RUN_ID}/preview").json(), expected)
        markdown = self.client.get(f"/api/runs/{RUN_ID}/preview.md").text
        self.assertIn("exact payloads", markdown)
        self.assertIn(expected["doc_payload"]["weekly_pulse"], markdown)

    def test_unknown_run_is_404(self):
        self.assertEqual(self.client.get("/api/runs/missing/preview").status_code, 404)

    def test_approval_writes_only_to_ephemeral_runtime(self):
        response = self.client.post(
            f"/api/runs/{RUN_ID}/approval",
            json={"approver": "api-reviewer@example.com"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "approved")
        self.assertIsNotNone(body["token"])
        self.assertEqual(body["token"]["artifact_version"], 1)
        self.assertEqual(
            body["token_path"],
            str(self.runtime / "artifacts" / "runs" / RUN_ID / "approval_token.json"),
        )

        ephemeral_token = self.runtime / "artifacts" / "runs" / RUN_ID / "approval_token.json"
        ephemeral_audit = self.runtime / "store" / "audit.jsonl"
        self.assertTrue(ephemeral_token.exists())
        self.assertTrue(ephemeral_audit.exists())
        self.assertIn("approval_granted", ephemeral_audit.read_text(encoding="utf-8"))
        self.assertEqual(digest(self.real_token), self.token_before)
        self.assertEqual(digest(self.real_audit), self.audit_before)

        events = self.client.get(f"/api/runs/{RUN_ID}/audit").json()["events"]
        self.assertTrue(any(e["event"] == "approval_granted" for e in events))

    def test_reject_endpoint_issues_no_token(self):
        response = self.client.post(
            f"/api/runs/{RUN_ID}/approval",
            json={"approver": "api-reviewer@example.com", "reject": True, "reason": "no"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "rejected")
        self.assertIsNone(body["token"])

    def test_commit_endpoint_writes_only_to_ephemeral_runtime(self):
        real_notes = ROOT / "store" / "notes.jsonl"
        real_drafts = ROOT / "store" / "drafts.jsonl"
        before = (digest(real_notes), digest(real_drafts))

        approved = self.client.post(
            f"/api/runs/{RUN_ID}/approval",
            json={"approver": "commit-reviewer@example.com"},
        ).json()
        token = approved["token"]
        self.assertIsNotNone(token)

        response = self.client.post(
            f"/api/runs/{RUN_ID}/commit", json={"token": token}
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "done")
        self.assertTrue(all(r["ok"] for r in body["results"].values()))

        ephemeral_notes = self.runtime / "store" / "notes.jsonl"
        ephemeral_drafts = self.runtime / "store" / "drafts.jsonl"
        self.assertTrue(ephemeral_notes.exists())
        self.assertTrue(ephemeral_drafts.exists())
        self.assertEqual(len(ephemeral_notes.read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual(len(ephemeral_drafts.read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual((digest(real_notes), digest(real_drafts)), before)

        replay = self.client.post(
            f"/api/runs/{RUN_ID}/commit", json={"token": body["token"]}
        )
        self.assertEqual(replay.status_code, 403)
        self.assertIn("single-use token exhausted", replay.json()["detail"])

    def test_partial_commit_can_be_retried_once_via_api(self):
        approved = self.client.post(
            f"/api/runs/{RUN_ID}/approval",
            json={"approver": "retry-reviewer@example.com"},
        ).json()
        token = approved["token"]

        original_append = orchestrator.notes.append_entry
        calls = {"count": 0}

        def flaky_append(payload):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("notes temporarily unavailable")
            return original_append(payload)

        with patch.object(orchestrator.notes, "append_entry", side_effect=flaky_append):
            first = self.client.post(
                f"/api/runs/{RUN_ID}/commit", json={"token": token}
            )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["status"], "partial_failure")

        retry = self.client.post(
            f"/api/runs/{RUN_ID}/commit", json={"token": token}
        )
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertEqual(retry.json()["status"], "done")
        self.assertEqual(calls["count"], 1)

        replay = self.client.post(
            f"/api/runs/{RUN_ID}/commit", json={"token": token}
        )
        self.assertEqual(replay.status_code, 403)
        self.assertIn("single-use token exhausted", replay.json()["detail"])

    def test_deployment_config_excludes_dev_files(self):
        config = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        fn = config["functions"]["app.py"]
        self.assertEqual(fn["maxDuration"], 60)
        # Vercel rejects functions.*.excludeFiles longer than 256 chars;
        # bundle exclusions live in .vercelignore instead.
        self.assertLessEqual(len(fn.get("excludeFiles", "")), 256)
        ignore = (ROOT / ".vercelignore").read_text(encoding="utf-8")
        for excluded in (
            "store/",
            "tests/",
            "__pycache__/",
            "groww_reviews.csv",
            "approval_token.json",
            ".env.*",
        ):
            self.assertIn(excluded, ignore)

    def test_runtime_requirements_exclude_heavy_pipeline_deps(self):
        runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertIn("fastapi", runtime)
        for heavy in ("scikit-learn", "numpy", "pytest"):
            self.assertNotIn(heavy, runtime)
        dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8").lower()
        for needed in ("scikit-learn", "numpy", "pytest", "httpx"):
            self.assertIn(needed, dev)


if __name__ == "__main__":
    unittest.main()
