"""Append-only audit trail for every approval decision and gated write.

``AUDIT`` is a module-level path so tests can redirect it to a temporary store.
The file is never rewritten or truncated: records are appended with a UTC
timestamp and run id.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..paths import runtime_path

# Optional override hook used by tests. By default the trail is written to the
# writable runtime directory (project-local normally, /tmp on Vercel).
AUDIT: Path | None = None


def audit_path() -> Path:
    return AUDIT if AUDIT is not None else runtime_path("store", "audit.jsonl")


def log(event: str, run_id: str, **fields) -> dict:
    """Append one immutable audit record and return it."""
    rec = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "run_id": run_id,
        **fields,
    }
    path = audit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return rec


def read_events(run_id: str | None = None) -> list[dict]:
    """Read the audit trail, optionally filtered to one run (test/audit aid)."""
    path = audit_path()
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(json.loads(line))
    if run_id is not None:
        events = [e for e in events if e.get("run_id") == run_id]
    return events
