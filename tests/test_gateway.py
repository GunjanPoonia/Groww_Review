"""Phase 9 safety tests for the approval gateway."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from src.adapters import audit, email, notes
from src.gateway import GateDenied, Gateway
from src.phase1 import load_config

CFG = load_config("config.yaml")


class GatewaySafetyTests(unittest.TestCase):
    def test_reject_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            store = tmp / "store"
            store.mkdir(parents=True)
            notes = store / "notes.jsonl"
            drafts = store / "drafts.jsonl"
            notes.write_text('{"seed":1}\n', encoding="utf-8")
            drafts.write_text('{"seed":1}\n', encoding="utf-8")
            before = (notes.read_bytes(), drafts.read_bytes())

            with patch.object(audit, "AUDIT", store / "audit.jsonl"):
                gw = Gateway(CFG)
                gw.mark("r1", "AWAITING_APPROVAL")
                gw.reject("r1", "pm@example.internal", "wrong fee")

            after = (notes.read_bytes(), drafts.read_bytes())
            self.assertEqual(after, before)
            audit_lines = (store / "audit.jsonl").read_text(encoding="utf-8").splitlines()
            events = [json.loads(line) for line in audit_lines]
            self.assertEqual([e["event"] for e in events], ["approval_rejected"])
            self.assertEqual(events[0]["approver"], "pm@example.internal")

    def test_expired_token_blocked_and_audited(self):
        with tempfile.TemporaryDirectory() as td:
            audit_path = Path(td) / "store" / "audit.jsonl"
            with patch.object(audit, "AUDIT", audit_path):
                gw = Gateway(CFG)
                gw.mark("run_exp", "AWAITING_APPROVAL")
                token = gw.request_approval("run_exp", 1, "reviewer@example.com")
                token.expires_at = (
                    datetime.now(timezone.utc) - timedelta(seconds=1)
                ).isoformat()

                with self.assertRaises(GateDenied) as ctx:
                    gw.authorize(token, "notes.append_entry", "run_exp", 1)
                self.assertEqual(str(ctx.exception), "expired token")

                blocked = [
                    e
                    for e in audit.read_events("run_exp")
                    if e["event"] == "tool_blocked"
                ]
                self.assertEqual(len(blocked), 1)
                self.assertEqual(blocked[0]["reason"], "expired")
                self.assertEqual(blocked[0]["capability"], "notes.append_entry")

    def test_invalid_token_cannot_reach_real_adapters(self):
        with tempfile.TemporaryDirectory() as td:
            store = Path(td) / "store"
            with (
                patch.object(audit, "AUDIT", store / "audit.jsonl"),
                patch.object(notes, "NOTES", store / "notes.jsonl"),
                patch.object(email, "DRAFTS", store / "drafts.jsonl"),
            ):
                gw = Gateway(CFG)
                gw.mark("run_bad", "AWAITING_APPROVAL")
                token = gw.request_approval("run_bad", 1, "reviewer@example.com")

                with self.assertRaises(GateDenied):
                    gw.authorize(token, "notes.append_entry", "other_run", 1)

                self.assertFalse((store / "notes.jsonl").exists())
                self.assertFalse((store / "drafts.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
