"""Phase 8 — interactive CLI approval surface.

Shows the exact preview, then blocks until the operator approves, rejects,
edits (revalidates a new version), or quits. No store writes happen before an
explicit approval token is issued.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from ..adapters import audit
from ..artifacts import write_json
from ..gateway import GateDenied, Gateway
from ..orchestrator import commit as commit_run
from ..paths import resolve_run_dir, writable_path
from ..phase1 import load_config
from ..phase4 import build_artifacts, run_phase1
from ..validators import validate_all
from .preview import render


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_preview(run_id: str, version: int = 1) -> dict:
    run_dir = resolve_run_dir(run_id)
    versioned = run_dir / f"preview.v{version}.json"
    if versioned.is_file():
        return _load_json(versioned)
    canonical = run_dir / "preview.json"
    if version == 1 and canonical.is_file():
        return _load_json(canonical)
    raise FileNotFoundError(f"no preview for {run_id} v{version}")


def render_preview(preview: dict, output_fn=print) -> None:
    output_fn(render(preview))


def revalidate_preview(
    run_id: str,
    version: int,
    cfg: dict,
    config_path: str | Path,
    csv_path: str | Path,
    pulse_text: str,
    explainer_text: str,
) -> tuple[dict | None, object]:
    run_dir = resolve_run_dir(run_id)
    base = load_preview(run_id, 1)
    rows, _window, _stats = run_phase1(csv_path, config_path)
    artifacts = build_artifacts(run_dir, cfg, rows)

    artifacts["pulse"]["text"] = pulse_text
    artifacts["pulse"]["word_count"] = len(pulse_text.split())
    artifacts["explainer"]["text"] = explainer_text
    artifacts["explainer"]["bullets"] = [
        line.lstrip("- ").strip()
        for line in explainer_text.splitlines()
        if line.strip().startswith("- ")
    ]
    artifacts["doc_payload"]["weekly_pulse"] = pulse_text
    artifacts["doc_payload"]["explanation_bullets"] = artifacts["explainer"]["bullets"]
    artifacts["email_payload"]["body"] = (
        pulse_text + "\n\n--- Reusable support snippet ---\n" + explainer_text
    )

    report = validate_all(artifacts, cfg, rows)
    if not report.ok:
        write_json(
            run_dir / "validation_failed.json",
            {"ok": False, "errors": report.errors, "warnings": report.warnings, "phase": 8},
        )
        return None, report

    preview = {
        "run_id": run_id,
        "artifact_version": version,
        "doc_payload": artifacts["doc_payload"],
        "email_payload": artifacts["email_payload"],
        "warnings": list(report.warnings),
    }
    write_json(run_dir / f"preview.v{version}.json", preview)
    return preview, report


def approve_loop(
    run_id: str,
    preview: dict,
    gateway: Gateway,
    cfg: dict,
    *,
    version: int = 1,
    config_path: str | Path = "config.yaml",
    csv_path: str | Path = "groww_reviews.csv",
    input_fn=input,
    output_fn=print,
) -> dict | None:
    """Block until the operator makes an explicit decision."""
    render_preview(preview, output_fn=output_fn)
    current_preview = preview
    current_version = version

    while True:
        choice = str(
            input_fn("Approve / Reject / Edit then approve / Quit: ")
        ).strip().lower()
        if not choice:
            output_fn("Decision required. No writes occurred.")
            continue

        if choice.startswith("a"):
            approver = str(input_fn("Approver identity: ")).strip()
            if not approver:
                output_fn("Approver identity required. No writes occurred.")
                continue
            try:
                if gateway.state(run_id) != "AWAITING_APPROVAL":
                    gateway.prepare(run_id, current_version)
                token = gateway.request_approval(run_id, current_version, approver)
            except GateDenied as exc:
                output_fn(f"Blocked: {exc}")
                continue
            results = commit_run(run_id, current_version, token, gateway)
            output_fn(json.dumps(results, ensure_ascii=False))
            return results

        if choice.startswith("r"):
            reason = str(input_fn("Reason: ")).strip() or "no reason"
            approver = str(input_fn("Identity: ")).strip() or "unknown"
            if gateway.state(run_id) != "AWAITING_APPROVAL":
                gateway.prepare(run_id, current_version)
            gateway.reject(run_id, approver, reason)
            output_fn("Rejected — no writes occurred.")
            return {"status": "rejected"}

        if choice.startswith("e"):
            pulse_path = str(input_fn("Edited pulse.md path (blank to keep current): ")).strip()
            expl_path = str(
                input_fn("Edited explainer.md path (blank to keep current): ")
            ).strip()
            run_dir = resolve_run_dir(run_id)
            pulse_text = (
                Path(pulse_path).read_text(encoding="utf-8")
                if pulse_path
                else (run_dir / "pulse.md").read_text(encoding="utf-8")
            )
            explainer_text = (
                Path(expl_path).read_text(encoding="utf-8")
                if expl_path
                else (run_dir / "explainer.md").read_text(encoding="utf-8")
            )
            next_version = current_version + 1
            new_preview, report = revalidate_preview(
                run_id,
                next_version,
                cfg,
                config_path,
                csv_path,
                pulse_text,
                explainer_text,
            )
            if new_preview is None:
                output_fn("Validation failed; preview not updated:")
                for err in report.errors:
                    output_fn(f"  ! {err}")
                continue
            current_preview = new_preview
            current_version = next_version
            gateway.mark(run_id, "AWAITING_APPROVAL")
            audit.log("approval_requested", run_id, version=current_version)
            output_fn(f"New artifact_version={current_version}; re-validated.")
            render_preview(current_preview, output_fn=output_fn)
            continue

        if choice.startswith("q"):
            output_fn("Quit — no writes occurred.")
            return None

        output_fn("Unrecognized choice. No writes occurred.")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 8 — approval CLI")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--csv", default="groww_reviews.csv")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--approve", action="store_true", help="non-interactive approve")
    parser.add_argument("--reject", action="store_true", help="non-interactive reject")
    parser.add_argument("--approver", default="")
    parser.add_argument("--reason", default="")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    preview = load_preview(args.run_id, args.version)
    gateway = Gateway(cfg)
    gateway.mark(args.run_id, "AWAITING_APPROVAL")
    audit.log("approval_requested", args.run_id, version=args.version)

    if args.reject:
        if not args.approver:
            print("Approver identity required for rejection.", file=sys.stderr)
            return 2
        gateway.reject(args.run_id, args.approver, args.reason or "no reason")
        print("Rejected — no writes occurred.")
        return 0

    if args.approve:
        if not args.approver:
            print("Approver identity required.", file=sys.stderr)
            return 2
        render_preview(preview)
        token = gateway.request_approval(args.run_id, args.version, args.approver)
        results = commit_run(args.run_id, args.version, token, gateway)
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0 if all(r.get("ok") for r in results.values()) else 1

    approve_loop(
        args.run_id,
        preview,
        gateway,
        cfg,
        version=args.version,
        config_path=args.config,
        csv_path=args.csv,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
