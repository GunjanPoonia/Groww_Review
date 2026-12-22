"""Phase 4 runner — Validation / Guardrail Chain.

Assembles the prospective doc/email payloads, runs every check, and records a
``validation_result.json``. A failed report blocks Phase 5's preview: no
``preview*.json`` is ever written by this phase. Nothing is written to store/.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .artifacts import write_json
from .models import Review, ValidationReport
from .phase1 import load_config, run_phase1
from .phase3 import resolve_run_dir
from .validators import validate_all


def build_artifacts(run_dir: Path, cfg: dict, rows: list[Review]) -> dict:
    """Assemble Phase 2/3 outputs plus the exact payloads to be validated."""
    insights = json.loads((run_dir / "insights.json").read_text(encoding="utf-8"))
    outputs = json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))
    run_date = str(outputs["run_date"])

    top_objects: list[dict] = []
    for name in insights.get("top_3", []):
        match = next(
            (t for t in insights.get("themes", []) if t.get("theme_name") == name), None
        )
        if match:
            top_objects.append(match)

    doc_payload = {
        "date": run_date,
        "top_themes": [
            {
                "theme": t["theme_name"],
                "review_count": t["review_count"],
                "share_pct": t["share_pct"],
                "sentiment": t["sentiment"],
            }
            for t in top_objects
        ],
        "weekly_pulse": outputs["weekly_pulse"],
        "identified_fee_issue": outputs["identified_fee_issue"],
        "explanation_bullets": outputs["explanation_bullets"],
        "source_links": outputs["source_links"],
    }
    email_payload = {
        "subject": f"Weekly Product Pulse + Customer Clarification — {run_date}",
        "body": outputs["weekly_pulse"]
        + "\n\n--- Reusable support snippet ---\n"
        + outputs["explainer"],
        "auto_send": False,
    }
    return {
        "run_id": insights["run_id"],
        "run_date": run_date,
        "insights": insights,
        "pulse": {"text": outputs["weekly_pulse"], "word_count": outputs["pulse_word_count"]},
        "explainer": {
            "text": outputs["explainer"],
            "bullets": outputs["explanation_bullets"],
            "source_links": outputs["source_links"],
            "flag": outputs["verification_flag"],
        },
        "doc_payload": doc_payload,
        "email_payload": email_payload,
    }


def run_phase4(
    run_id: str | None = None,
    config_path: str | Path = "config.yaml",
    csv_path: str | Path = "groww_reviews.csv",
) -> tuple[Path, ValidationReport, dict]:
    cfg = load_config(config_path)
    run_dir = resolve_run_dir(run_id)
    rows, _window, _stats = run_phase1(csv_path, config_path)
    artifacts = build_artifacts(run_dir, cfg, rows)
    report = validate_all(artifacts, cfg, rows)

    result = {
        "run_id": artifacts["run_id"],
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "ok": report.ok,
        "errors": report.errors,
        "warnings": report.warnings,
        "preview_allowed": report.ok,
        "doc_payload_keys": sorted(artifacts["doc_payload"]),
        "email_subject": artifacts["email_payload"]["subject"],
    }
    write_json(run_dir / "validation_result.json", result)
    if not report.ok:
        write_json(run_dir / "validation_failed.json", result)
    return run_dir, report, artifacts


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 4 — Validation / Guardrail Chain")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--csv", default="groww_reviews.csv")
    args = parser.parse_args(argv)

    run_dir, report, artifacts = run_phase4(args.run_id, args.config, args.csv)
    print("Phase 4 — Validation / Guardrail Chain")
    print(f"  Run dir:           {run_dir}")
    print(f"  Result:            {'PASS' if report.ok else 'FAIL'}")
    print(f"  Errors:            {len(report.errors)}")
    for err in report.errors:
        print(f"    ! {err}")
    print(f"  Warnings:          {len(report.warnings)}")
    for warn in report.warnings:
        print(f"    ~ {warn}")
    print(f"  Doc payload keys:  {sorted(artifacts['doc_payload'])}")
    print(f"  Email subject:     {artifacts['email_payload']['subject']}")
    print("  Preview written:   NO (Phase 4 never writes preview.json)")
    print("  store/: untouched (no Notes/Doc, email or audit writes in Phase 4).")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
