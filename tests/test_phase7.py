"""Phase 7 exit-criteria tests (stdlib unittest)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import jsonschema

from src import orchestrator
from src.adapters import audit, email, notes
from src.adapters.base import REGISTRY
from src.gateway import GateDenied, Gateway
from src.phase1 import load_config

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
REAL_PREVIEW = ROOT / "artifacts/runs/run_20261221_175315_ee64/preview.json"


class Phase7Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)

        self.run_id = f"run_test_{self._testMethodName}"
        self.run_dir = base / "run"
        self.run_dir.mkdir()
        self.preview = json.loads(REAL_PREVIEW.read_text(encoding="utf-8"))
        self.preview["run_id"] = self.run_id
        (self.run_dir / "preview.json").write_text(
            json.dumps(self.preview, ensure_ascii=False, sort_keys=True),
            encoding="utf-8",
        )

        self.store_dir = base / "store"
        self.notes_path = self.store_dir / "notes.jsonl"
        self.drafts_path = self.store_dir / "drafts.jsonl"
        self.audit_path = self.store_dir / "audit.jsonl"

        self._patches = [
            patch.object(orchestrator, "resolve_run_dir", return_value=self.run_dir),
            patch.object(audit, "AUDIT", self.audit_path),
            patch.object(notes, "NOTES", self.notes_path),
            patch.object(email, "DRAFTS", self.drafts_path),
        ]
        for patcher in self._patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def gateway_and_token(self):
        gateway = Gateway(CFG)
        gateway.prepare(self.run_id, 1)
        token = gateway.request_approval(self.run_id, 1, "reviewer@example.com")
        return gateway, token

    @staticmethod
    def read_lines(path: Path) -> list[dict]:
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    def test_registry_contains_only_two_draft_safe_capabilities(self):
        self.assertEqual(
            set(REGISTRY), {"notes.append_entry", "email.create_draft"}
        )
        self.assertNotIn("email.send", REGISTRY)
        self.assertFalse(any("submit" in name for name in REGISTRY))
        self.assertEqual(REGISTRY["notes.append_entry"]["mode"], "append_only")
        self.assertEqual(REGISTRY["email.create_draft"]["mode"], "draft_only")
        self.assertEqual(
            REGISTRY["email.create_draft"]["forbidden"],
            ["send", "submit", "schedule_send"],
        )
        self.assertFalse(hasattr(email, "send_function"))
        self.assertFalse(hasattr(email, "submit_function"))

    def test_notes_adapter_enforces_exact_six_key_payload(self):
        entry_id = notes.append_entry(self.preview["doc_payload"])
        self.assertTrue(entry_id.startswith("doc_"))
        records = self.read_lines(self.notes_path)
        self.assertEqual(len(records), 1)
        self.assertEqual(
            set(records[0]) - {"entry_id", "logged_at"},
            set(self.preview["doc_payload"]),
        )
        self.assertEqual(len(set(self.preview["doc_payload"])), 6)
        self.assertEqual(records[0]["weekly_pulse"], self.preview["doc_payload"]["weekly_pulse"])
        self.assertTrue(records[0]["logged_at"].endswith("+00:00"))

        bad_payload = dict(self.preview["doc_payload"], extra_key="x")
        with self.assertRaises(jsonschema.ValidationError):
            notes.append_entry(bad_payload)
        self.assertEqual(len(self.read_lines(self.notes_path)), 1)

    def test_email_adapter_creates_draft_only_with_prefix(self):
        email_payload = self.preview["email_payload"]
        draft_id = email.create_draft(email_payload["subject"], email_payload["body"])
        self.assertTrue(draft_id.startswith("dr_"))
        records = self.read_lines(self.drafts_path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["status"], "draft")
        self.assertEqual(records[0]["subject"], email_payload["subject"])
        self.assertEqual(records[0]["body"], email_payload["body"])
        self.assertNotIn("auto_send", records[0])
        self.assertIs(email_payload["auto_send"], False)

        with self.assertRaises(ValueError) as ctx:
            email.create_draft("Wrong subject", "body")
        self.assertEqual(str(ctx.exception), "subject must include the weekly pulse prefix")
        self.assertEqual(len(self.read_lines(self.drafts_path)), 1)

    def test_commit_writes_exactly_one_note_and_one_draft(self):
        gateway, token = self.gateway_and_token()
        results = orchestrator.commit(self.run_id, 1, token, gateway)

        self.assertEqual(set(results), {"notes.append_entry", "email.create_draft"})
        self.assertTrue(all(r["ok"] for r in results.values()))
        notes_records = self.read_lines(self.notes_path)
        draft_records = self.read_lines(self.drafts_path)
        self.assertEqual(len(notes_records), 1)
        self.assertEqual(len(draft_records), 1)

        self.assertEqual(
            notes_records[0]["entry_id"], results["notes.append_entry"]["result"]
        )
        self.assertEqual(
            draft_records[0]["draft_id"], results["email.create_draft"]["result"]
        )
        self.assertEqual(
            set(notes_records[0]) - {"entry_id", "logged_at"},
            set(self.preview["doc_payload"]),
        )
        self.assertIs(self.preview["email_payload"]["auto_send"], False)
        self.assertEqual(gateway.state(self.run_id), "DONE")

        events = audit.read_events(self.run_id)
        names = [event["event"] for event in events]
        for required in (
            "approval_requested",
            "approval_granted",
            "tool_called",
            "commit_done",
        ):
            self.assertIn(required, names)
        self.assertEqual(len([e for e in events if e["event"] == "tool_called"]), 2)
        self.assertTrue(all(event["ts"].endswith("+00:00") for event in events))

        with self.assertRaises(GateDenied) as ctx:
            orchestrator.commit(self.run_id, 1, token, gateway)
        self.assertEqual(str(ctx.exception), "single-use token exhausted (IMP-08)")
        self.assertEqual(len(self.read_lines(self.notes_path)), 1)
        self.assertEqual(len(self.read_lines(self.drafts_path)), 1)

    def test_invalid_token_blocks_before_any_adapter_is_reached(self):
        gateway, token = self.gateway_and_token()
        token.run_id = "some_other_run"
        with self.assertRaises(GateDenied) as ctx:
            orchestrator.commit(self.run_id, 1, token, gateway)
        self.assertEqual(str(ctx.exception), "stale token")
        self.assertFalse(self.notes_path.exists())
        self.assertFalse(self.drafts_path.exists())
        blocked = [
            event
            for event in audit.read_events("some_other_run")
            if event["event"] == "tool_blocked"
        ]
        self.assertEqual(len(blocked), 1)
        self.assertTrue(all(event["reason"] == "stale token" for event in blocked))

    def test_partial_failure_is_audited_and_allows_one_retry(self):
        gateway, token = self.gateway_and_token()
        original_append = notes.append_entry
        calls = {"count": 0}

        def flaky_append(payload):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("notes temporarily unavailable")
            return original_append(payload)

        with patch.object(notes, "append_entry", side_effect=flaky_append):
            first = orchestrator.commit(self.run_id, 1, token, gateway)

        self.assertFalse(first["notes.append_entry"]["ok"])
        self.assertTrue(first["email.create_draft"]["ok"])
        self.assertEqual(gateway.state(self.run_id), "PARTIAL_FAILURE")
        self.assertFalse(self.notes_path.exists())
        self.assertEqual(len(self.read_lines(self.drafts_path)), 1)
        partial = [
            event
            for event in audit.read_events(self.run_id)
            if event["event"] == "commit_partial_failure"
        ]
        self.assertEqual(len(partial), 1)

        with patch.object(notes, "append_entry", side_effect=flaky_append):
            second = orchestrator.commit(self.run_id, 1, token, gateway)

        self.assertTrue(all(result["ok"] for result in second.values()))
        self.assertEqual(calls["count"], 2)
        self.assertEqual(len(self.read_lines(self.notes_path)), 1)
        self.assertEqual(len(self.read_lines(self.drafts_path)), 1)
        self.assertEqual(gateway.state(self.run_id), "DONE")
        self.assertTrue(
            any(
                event["event"] == "commit_done"
                for event in audit.read_events(self.run_id)
            )
        )

        with self.assertRaises(GateDenied):
            orchestrator.commit(self.run_id, 1, token, gateway)

    def test_preview_is_the_only_commit_source_and_is_never_rewritten(self):
        before = self.run_dir.joinpath("preview.json").read_bytes()
        gateway, token = self.gateway_and_token()
        orchestrator.commit(self.run_id, 1, token, gateway)
        self.assertEqual(self.run_dir.joinpath("preview.json").read_bytes(), before)

        draft = self.read_lines(self.drafts_path)[0]
        self.assertEqual(draft["subject"], self.preview["email_payload"]["subject"])
        self.assertEqual(draft["body"], self.preview["email_payload"]["body"])

    def test_versioned_preview_is_honoured(self):
        versioned = self.run_dir / "preview.v2.json"
        preview = dict(self.preview, artifact_version=2)
        versioned.write_text(
            json.dumps(preview, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        gateway = Gateway(CFG)
        gateway.prepare(self.run_id, 2)
        token = gateway.request_approval(self.run_id, 2, "reviewer@example.com")

        results = orchestrator.commit(self.run_id, 2, token, gateway)
        self.assertTrue(all(result["ok"] for result in results.values()))
        self.assertEqual(len(self.read_lines(self.notes_path)), 1)

    def test_non_draft_email_payload_is_rejected_before_writes(self):
        preview = dict(self.preview, email_payload=dict(self.preview["email_payload"]))
        preview["email_payload"]["auto_send"] = True
        (self.run_dir / "preview.json").write_text(
            json.dumps(preview, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        gateway, token = self.gateway_and_token()
        with self.assertRaises(ValueError) as ctx:
            orchestrator.commit(self.run_id, 1, token, gateway)
        self.assertEqual(str(ctx.exception), "auto_send must be false")
        self.assertFalse(self.notes_path.exists())
        self.assertFalse(self.drafts_path.exists())


if __name__ == "__main__":
    unittest.main()
