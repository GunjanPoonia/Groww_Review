"""Capability registry — structural enforcement of draft-only writes.

Only two capabilities exist. There is deliberately no third capability that
could modify or transmit content outside the reviewed preview.
"""
from __future__ import annotations

REGISTRY = {
    "notes.append_entry": {"mode": "append_only", "forbidden": ["overwrite", "delete"]},
    "email.create_draft": {
        "mode": "draft_only",
        "forbidden": ["send", "submit", "schedule_send"],
    },
}


def assert_capability(name: str) -> None:
    """Raise unless ``name`` is a registered capability."""
    if name not in REGISTRY:
        raise PermissionError(f"capability not registered: {name}")


def capability_names() -> tuple[str, ...]:
    """Return the stable, ordered capability names."""
    return tuple(REGISTRY)
