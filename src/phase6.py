"""Phase 6 runner — Approval Gateway and Audit.

Reads Phase 5's ``preview.json``, records the decision chain in the append-only
audit log, and issues a scoped, time-limited, single-use token only after an
explicit approver identity is supplied. This phase writes only to
``store/audit.jsonl`` (and an artifact copy of a granted token); it never
creates or edits ``notes.jsonl`` / ``drafts.jsonl``.

Run from the repository root::

    python -m src.phase6 --run-id run_20261221_175315_ee64 --approver "reviewer@example.com"
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .adapters import audit
from .artifacts import write_json
from .gateway import GateDenied, Gateway
from .models import ApprovalToken
from .phase1 import load_config
from .phase3 import resolve_run_dir


def _read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def run_phase6(
    run_id: str | None = None,
    config_path: str | Path = "config.yaml",
    approver: str | None = None,
    reject: bool = False,
    reason: str = "",
) -> tuple[Path, ApprovalToken | None, bool]:
    """Execute the decision chain.

    Returns ``(run_dir, token, preview_allowed)``. ``token`` is ``None`` on a
    rejection, a pending decision, or a failed validation.
    """
    cfg = load_config(config_path)
    run_dir = resolve_run_dir(run_id)
    preview = _read_json(run_dir / "preview.json")
    if preview is None:
        raise FileNotFoundError(f"missing Phase 5 preview.json in {run_dir}")

    actual_run_id = str(preview["run_id"])
    version = int(preview["artifact_version"])
    audit.log("run_started", actual_run_id, artifact_version=version)

    if (run_dir / "insights.json").is_file():
        audit.log("insights_persisted", actual_run_id, artifact_version=version)

    validation = _read_json(run_dir / "validation_result.json")
    passed = bool(
        validation
        and validation.get("ok") is True
        and validation.get("preview_allowed") is True
    )
    if passed:
        audit.log("validation_passed", actual_run_id, artifact_version=version)
    else:
        audit.log(
            "validation_failed",
            actual_run_id,
            artifact_version=version,
            reason="missing or non-passing validation_result.json",
        )
        return run_dir, None, False

    gateway = Gateway(cfg)
    gateway.prepare(actual_run_id, version)

    if reject:
        gateway.reject(actual_run_id, approver or "unknown", reason)
        return run_dir, None, True

    if not approver or not str(approver).strip():
        audit.log("approval_pending", actual_run_id, version=version)
        return run_dir, None, True

    token = gateway.request_approval(actual_run_id, version, approver)
    write_json(run_dir / "approval_token.json", asdict(token))
    return run_dir, token, True


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 6 — Approval Gateway and Audit")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--approver", default=None, help="identity granting approval")
    parser.add_argument("--reject", action="store_true")
    parser.add_argument("--reason", default="")
    args = parser.parse_args(argv)

    try:
        run_dir, token, preview_allowed = run_phase6(
            args.run_id, args.config, args.approver, args.reject, args.reason
        )
    except (GateDenied, FileNotFoundError) as exc:
        print("Phase 6 — Approval Gateway and Audit")
        print(f"  Result:            BLOCKED — {exc}")
        return 1

    print("Phase 6 — Approval Gateway and Audit")
    print(f"  Run dir:           {run_dir}")
    print(f"  Preview allowed:   {preview_allowed}")
    if token:
        print(f"  Token:             {token.token_id}")
        print(f"  Approver:          {token.approver}")
        print(f"  Scope:             {token.scope}")
        print(f"  Expires at:        {token.expires_at}")
        print(f"  Token artifact:    {run_dir / 'approval_token.json'}")
    elif args.reject:
        print("  Decision:          REJECTED — no token issued")
    elif not preview_allowed:
        print("  Decision:          BLOCKED — no token issued")
    else:
        print("  Decision:          PENDING — no token issued")
    print("  Audit events:      store/audit.jsonl (append-only)")
    print("  notes/drafts:      untouched by Phase 6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
