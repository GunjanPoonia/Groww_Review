"""Phase 7 — Email adapter: create drafts only.

There is intentionally no transmit function and no matching registry entry;
every record is persisted with ``status="draft"`` for human review.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from ..paths import runtime_path
from .base import assert_capability

# Optional override hook used by tests. By default drafts land in the writable
# runtime directory (project-local normally, /tmp on Vercel).
DRAFTS: Path | None = None

SUBJECT_PREFIX = "Weekly Product Pulse + Customer Clarification — "


def drafts_path() -> Path:
    return DRAFTS if DRAFTS is not None else runtime_path("store", "drafts.jsonl")


def create_draft(subject: str, body: str) -> str:
    """Persist one draft record after checking the reviewed subject prefix."""
    assert_capability("email.create_draft")
    if not str(subject).startswith(SUBJECT_PREFIX):
        raise ValueError("subject must include the weekly pulse prefix")

    draft_id = f"dr_{uuid.uuid4()}"
    rec = {"draft_id": draft_id, "status": "draft", "subject": subject, "body": body}
    path = drafts_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return draft_id
