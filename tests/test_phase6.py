"""Phase 6 exit-criteria tests (stdlib unittest; also discoverable by pytest)."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from src.adapters import audit
from src.gateway import GateDenied, Gateway
from src.phase1 import load_config
from src.phase2 import run_phase2
from src.phase3 import run_phase3
from src.phase4 import run_phase4
from src.phase5 import run_phase5
from src.phase6 import run_phase6

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")
RUN_ID = "run_test_phase6"


class Phase6GatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.store_dir = Path(cls._tmp.name) / "store"
        cls.audit_path = cls.store_dir / "audit.jsonl"
        cls._patcher = patch.object(audit, "AUDIT", cls.audit_path)
        cls._patcher.start()
        cls.addClassCleanup(cls._patcher.stop)
        cls.addClassCleanup(cls._tmp.cleanup)

        run_phase2(
            ROOT / "groww_reviews.csv", ROOT / "config.yaml", run_id=RUN_ID
        )
        cls.run_dir, _ = run_phase3(RUN_ID, ROOT / "config.yaml", "2026-12-21")
        run_phase4(RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv")
        cls.run_dir, _, _, _ = run_phase5(
            RUN_ID, ROOT / "config.yaml", ROOT / "groww_reviews.csv"
        )
        stale = cls.run_dir / "approval_token.json"
        if stale.exists():
            stale.unlink()
        cls.run_dir, cls.token, cls.preview_allowed = run_phase6(
            RUN_ID, ROOT / "config.yaml", approver="reviewer@example.com"
        )

    def grant(self, run_id: str, approver: str = "reviewer@example.com"):
        gateway = Gateway(CFG)
        gateway.prepare(run_id, 1)
        return gateway, gateway.request_approval(run_id, 1, approver)

    def test_grant_creates_scoped_time_limited_token(self):
        self.assertIsNotNone(self.token)
        self.assertTrue(self.preview_allowed)
        self.assertEqual(self.token.run_id, RUN_ID)
        self.assertEqual(self.token.artifact_version, 1)
        self.assertEqual(self.token.approver, "reviewer@example.com")
        self.assertEqual(
            self.token.scope, ["notes.append_entry", "email.create_draft"]
        )
        self.assertTrue(self.token.single_use)
        self.assertFalse(self.token.used)
        approved = datetime.fromisoformat(self.token.approved_at)
        expires = datetime.fromisoformat(self.token.expires_at)
        self.assertEqual(
            int((expires - approved).total_seconds()),
            CFG["approval"]["token_ttl_seconds"],
        )
        saved = json.loads(
            (self.run_dir / "approval_token.json").read_text(encoding="utf-8")
        )
        self.assertEqual(saved["token_id"], self.token.token_id)

    def test_every_decision_event_has_run_id_and_timestamp(self):
        events = audit.read_events(RUN_ID)
        names = [e["event"] for e in events]
        for required in (
            "run_started",
            "insights_persisted",
            "validation_passed",
            "approval_requested",
            "approval_granted",
        ):
            self.assertIn(required, names)
        for event in events:
            self.assertEqual(event["run_id"], RUN_ID)
            self.assertTrue(event["ts"].endswith("+00:00"))
            datetime.fromisoformat(event["ts"])

    def test_empty_approver_is_denied(self):
        gateway = Gateway(CFG)
        gateway.prepare("empty_approver_run", 1)
        for value in ("", "   "):
            with self.assertRaises(GateDenied) as ctx:
                gateway.request_approval("empty_approver_run", 1, value)
            self.assertEqual(str(ctx.exception), "approver identity required")

    def test_request_requires_awaiting_approval(self):
        gateway = Gateway(CFG)
        with self.assertRaises(GateDenied) as ctx:
            gateway.request_approval("never_prepared", 1, "reviewer@example.com")
        self.assertEqual(str(ctx.exception), "not awaiting approval")

    def test_expired_stale_out_of_scope_tokens_are_blocked_and_audited(self):
        gateway, token = self.grant("block_run")
        with self.assertRaises(GateDenied) as stale:
            gateway.authorize(token, "notes.append_entry", "other_run", 1)
        self.assertEqual(str(stale.exception), "stale token")

        token.expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        ).isoformat()
        with self.assertRaises(GateDenied) as expired:
            gateway.authorize(token, "notes.append_entry", "block_run", 1)
        self.assertEqual(str(expired.exception), "expired token")

        token.expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=300)
        ).isoformat()
        with self.assertRaises(GateDenied) as scope:
            gateway.authorize(token, "email.send", "block_run", 1)
        self.assertEqual(str(scope.exception), "out of scope")

        blocked = [
            e
            for e in audit.read_events("block_run")
            if e["event"] == "tool_blocked"
        ]
        self.assertEqual(
            [e["reason"] for e in blocked],
            ["stale token", "expired", "out of scope"],
        )
        self.assertTrue(all(e["capability"] for e in blocked))

    def test_consume_is_single_use(self):
        gateway, token = self.grant("consume_run")
        gateway.consume(token)
        self.assertTrue(token.used)
        self.assertEqual(token.retry_count, 1)
        with self.assertRaises(GateDenied) as ctx:
            gateway.consume(token)
        self.assertEqual(str(ctx.exception), "single-use token exhausted (IMP-08)")

    def test_reject_issues_no_token_and_touches_no_notes_or_drafts(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "reject_run"
            tmp.mkdir(parents=True)
            for name in ("preview.json", "validation_result.json"):
                shutil.copy2(self.run_dir / name, tmp / name)
            preview = json.loads((tmp / "preview.json").read_text(encoding="utf-8"))
            preview["run_id"] = "reject_run"
            (tmp / "preview.json").write_text(
                json.dumps(preview, ensure_ascii=False, sort_keys=True), encoding="utf-8"
            )
            with patch("src.phase6.resolve_run_dir", return_value=tmp):
                _, token, allowed = run_phase6(
                    "reject_run",
                    ROOT / "config.yaml",
                    approver="rejector@example.com",
                    reject=True,
                    reason="insufficient evidence",
                )
            self.assertIsNone(token)
            self.assertTrue(allowed)
            self.assertFalse((tmp / "approval_token.json").exists())
            self.assertFalse((self.store_dir / "notes.jsonl").exists())
            self.assertFalse((self.store_dir / "drafts.jsonl").exists())
            rejected = [
                e
                for e in audit.read_events("reject_run")
                if e["event"] == "approval_rejected"
            ]
            self.assertTrue(rejected)
            self.assertEqual(rejected[-1]["reason"], "insufficient evidence")

    def test_validation_failure_issues_no_token(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "failed_run"
            tmp.mkdir(parents=True)
            shutil.copy2(self.run_dir / "preview.json", tmp / "preview.json")
            preview = json.loads((tmp / "preview.json").read_text(encoding="utf-8"))
            preview["run_id"] = "failed_run"
            (tmp / "preview.json").write_text(
                json.dumps(preview, ensure_ascii=False, sort_keys=True), encoding="utf-8"
            )
            (tmp / "validation_result.json").write_text(
                json.dumps({"ok": False, "preview_allowed": False}), encoding="utf-8"
            )
            with patch("src.phase6.resolve_run_dir", return_value=tmp):
                _, token, allowed = run_phase6(
                    "failed_run", ROOT / "config.yaml", approver="reviewer@example.com"
                )
            self.assertIsNone(token)
            self.assertFalse(allowed)
            self.assertFalse((tmp / "approval_token.json").exists())
            failed = [
                e for e in audit.read_events("failed_run")
                if e["event"] == "validation_failed"
            ]
            self.assertTrue(failed)

    def test_phase6_only_writes_audit_under_store(self):
        files = sorted(p.name for p in self.store_dir.iterdir())
        self.assertEqual(files, ["audit.jsonl"])


if __name__ == "__main__":
    unittest.main()
