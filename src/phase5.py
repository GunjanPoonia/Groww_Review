"""Phase 5 runner — Run Artifacts and Preview.

Persists immutable evidence and renders exactly what would be committed. The
preview is written **only after** a fresh validation passes; on failure a
``validation_failed.json`` is written, any stale ``preview.json`` is removed,
and ``PreviewBlocked`` is raised. Nothing is ever written to ``store/``.

Run from the repository root::

    python -m src.phase5 --run-id run_20261221_175315_ee64
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from .artifacts import ARTIFACT_VERSION, make_manifest, write_json, write_manifest
from .paths import writable_path
from .llm import LLMClient
from .models import Manifest, ValidationReport
from .phase1 import load_config, run_phase1
from .phase3 import resolve_run_dir
from .phase4 import build_artifacts
from .ui.preview import render
from .validators import validate_all

REQUIRED_INPUTS = ("insights.json", "pulse.md", "explainer.md", "link_checks.json")


class PreviewBlocked(Exception):
    """Raised when validation fails and no preview may be produced."""

    def __init__(self, report: ValidationReport):
        self.report = report
        super().__init__("; ".join(report.errors) or "validation failed")


def _verify_inputs(run_dir: Path) -> None:
    missing = [
        name
        for name in REQUIRED_INPUTS
        if not (run_dir / name).is_file() or (run_dir / name).stat().st_size == 0
    ]
    if missing:
        raise FileNotFoundError(f"missing or empty Phase 2/3 artifacts: {missing}")


def run_phase5(
    run_id: str | None = None,
    config_path: str | Path = "config.yaml",
    csv_path: str | Path = "groww_reviews.csv",
) -> tuple[Path, dict, Manifest, ValidationReport]:
    """Assemble, validate, and persist the run's preview + manifest.

    Returns ``(run_dir, preview, manifest, report)`` on success. On failure,
    writes ``validation_failed.json`` and raises :class:`PreviewBlocked`.
    """
    cfg = load_config(config_path)
    run_dir = resolve_run_dir(run_id)
    _verify_inputs(run_dir)

    rows, window, _phase1_stats = run_phase1(csv_path, config_path)
    artifacts = build_artifacts(run_dir, cfg, rows)
    report = validate_all(artifacts, cfg, rows)

    if not report.ok:
        write_json(
            run_dir / "validation_failed.json",
            {
                "run_id": artifacts["run_id"],
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "phase": 5,
                "ok": False,
                "errors": report.errors,
                "warnings": report.warnings,
                "preview_allowed": False,
            },
        )
        stale = writable_path(run_dir / "preview.json")
        if stale.exists():
            stale.unlink()  # never leave a preview that contradicts a failed run
        raise PreviewBlocked(report)

    preview = {
        "run_id": artifacts["run_id"],
        "artifact_version": ARTIFACT_VERSION,
        "doc_payload": artifacts["doc_payload"],
        "email_payload": artifacts["email_payload"],
        "warnings": list(report.warnings),
    }
    manifest = make_manifest(
        artifacts["run_id"],
        window,
        {
            "total_reviews": window["total_reviews"],
            "substantive_reviews": window["substantive_reviews"],
        },
        cfg,
        LLMClient(cfg),
    )

    write_json(run_dir / "preview.json", preview)
    write_manifest(run_dir / "manifest.json", manifest)
    return run_dir, preview, manifest, report


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 5 — Run Artifacts and Preview")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--csv", default="groww_reviews.csv")
    args = parser.parse_args(argv)

    try:
        run_dir, preview, manifest, report = run_phase5(
            args.run_id, args.config, args.csv
        )
    except PreviewBlocked as exc:
        print("Phase 5 — Run Artifacts and Preview")
        print("  Result:            BLOCKED (validation failed)")
        for err in exc.report.errors:
            print(f"    ! {err}")
        print("  Preview written:   NO")
        print("  store/: untouched.")
        return 1

    print("Phase 5 — Run Artifacts and Preview")
    print(f"  Run dir:           {run_dir}")
    print(f"  Artifact version:  {preview['artifact_version']}")
    print(f"  Validation:        PASS ({len(report.warnings)} warning(s))")
    print(f"  Manifest:          seed={manifest.seed} model={manifest.model}")
    print(f"  Config hash:       {manifest.config_hash}")
    print("  Files written:     preview.json, manifest.json")
    print("  store/: untouched (no Notes/Doc, email or audit writes in Phase 5).")
    print()
    print(render(preview))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
