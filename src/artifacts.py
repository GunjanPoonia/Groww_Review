"""Shared run-artifact helpers (Phase 5).

Artifacts under ``artifacts/runs/<run_id>/`` are the immutable evidence for a
run. Phase 5 adds only ``preview.json`` and ``manifest.json``; it never writes
to ``store/``.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .models import Manifest
from .paths import writable_path

ARTIFACT_VERSION = 1


def run_dir(run_id: str) -> Path:
    """Return (and create if needed) the writable artifact dir for ``run_id``."""
    p = writable_path(Path("artifacts/runs") / run_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_json(path: Path, obj: object) -> Path:
    """Write deterministic JSON to the writable runtime location."""
    target = writable_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
    )
    return target


def config_hash(cfg: dict) -> str:
    """Short stable hash of the effective config, for run reproducibility."""
    payload = json.dumps(cfg, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def make_manifest(run_id: str, window: dict, stats: dict, cfg: dict, llm) -> Manifest:
    """Build the immutable provenance record for a validated run."""
    return Manifest(
        run_id=run_id,
        window_start=window["window_start"],
        window_end=window["window_end"],
        observed_start=window["observed_start"],
        observed_end=window["observed_end"],
        total_reviews=stats["total_reviews"],
        substantive_reviews=stats["substantive_reviews"],
        seed=cfg["seed"],
        model=llm.model,
        prompt_versions=dict(cfg["llm"]["prompt_versions"]),
        config_hash=config_hash(cfg),
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def write_manifest(path: Path, manifest: Manifest) -> Path:
    return write_json(path, asdict(manifest))
