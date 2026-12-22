"""Phase 7 — Notes adapter: append-only document records."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

from ..mcp_schemas import NOTES_APPEND_SCHEMA
from ..paths import runtime_path
from .base import assert_capability

# Optional override hook used by tests. By default records land in the writable
# runtime directory (project-local normally, /tmp on Vercel).
NOTES: Path | None = None


def notes_path() -> Path:
    return NOTES if NOTES is not None else runtime_path("store", "notes.jsonl")


def append_entry(payload: dict) -> str:
    """Validate the exact six-key payload and append one immutable record."""
    assert_capability("notes.append_entry")
    jsonschema.validate(payload, NOTES_APPEND_SCHEMA)

    entry_id = f"doc_{uuid.uuid4()}"
    rec = {
        "entry_id": entry_id,
        "logged_at": datetime.now(timezone.utc).isoformat(),
        **payload,
    }
    path = notes_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:  # atomic append in single process
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return entry_id
