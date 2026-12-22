"""Phase 9 gating test: no send capability may exist."""
from __future__ import annotations

import inspect
import unittest

from src.adapters import email as email_adapter
from src.adapters.base import REGISTRY


class NoSendCapabilityTests(unittest.TestCase):
    def test_no_send_capability(self):
        names = set(REGISTRY)
        self.assertNotIn("email.send", names)
        self.assertNotIn("email.submit", names)
        self.assertFalse(any("send" in n or "submit" in n for n in names))

    def test_registry_is_only_append_and_draft(self):
        self.assertEqual(set(REGISTRY), {"notes.append_entry", "email.create_draft"})
        self.assertEqual(REGISTRY["email.create_draft"]["mode"], "draft_only")
        self.assertIn("send", REGISTRY["email.create_draft"]["forbidden"])

    def test_email_module_has_no_send_like_callable(self):
        banned = ("send", "submit", "schedule", "deliver")
        public_callables = [
            name
            for name, value in inspect.getmembers(email_adapter, inspect.isfunction)
            if not name.startswith("_") and value.__module__ == email_adapter.__name__
        ]
        self.assertEqual(sorted(public_callables), ["create_draft", "drafts_path"])
        for name in public_callables:
            lowered = name.lower()
            self.assertFalse(any(token in lowered for token in banned), name)


if __name__ == "__main__":
    unittest.main()
