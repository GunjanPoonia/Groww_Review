"""Phase 8 — top-level generation pipeline.

Runs the Phase A/B handoff end-to-end: ingest, normalize, insights, outputs,
validation, and a gated preview artifact. It writes only run artifacts and the
append-only audit trail; it never writes notes or draft stores.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import artifacts, clustering, fee_detector, ingest, normalize, quotes, ranking
from .adapters import audit
from .explainer import choose_links, generate_explainer, verify_links
from .gateway import Gateway
from .llm import LLMClient
from .paths import input_path, writable_path
from .phase1 import load_config
from .pulse import count_words, generate_pulse
from .validators import validate_all


def derive_observation(themes, fee) -> str:
    """Deterministic observation used by the pulse skeleton."""
    names = " ".join(getattr(t, "theme_name", "") for t in themes).lower()
    if "broker" in names or "charge" in names:
        if getattr(fee, "key", "") == "brokerage":
            return (
                "Positive reviews cite no annual maintenance charge, while brokerage is the "
                "top complaint. Users are confused about how per-order charges apply, not "
                "whether a fee exists."
            )
        return (
            "Charge-related feedback is the leading complaint; users want clearer "
            "line-item explanations in the app."
        )
    lead = themes[0].theme_name if themes else "the leading theme"
    return f"The leading theme is {lead}; low-rating reviews cluster around recurring friction there."


def _make_run_id(today: date) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"run_{stamp}_{uuid.uuid4().hex[:4]}"


def generate(cfg: dict, csv_path: str | Path, today: date | None = None):
    """Run Phase A and return ``(run_id, preview_or_none, report)``."""
    run_date = today or date.today()
    run_id = _make_run_id(run_date)
    llm = LLMClient(cfg)
    gw = Gateway(cfg)
    gw.mark(run_id, "INGESTING")
    audit.log("run_started", run_id, config_hash=artifacts.config_hash(cfg))

    rows, stats = ingest.load_and_validate(str(input_path(csv_path)))
    rows, window = normalize.window_and_normalize(rows, cfg["window_weeks"], run_date)
    cut = run_date - timedelta(days=7)
    window["last7"] = sum(r.date >= cut.isoformat() for r in rows)
    gw.mark(run_id, "INSIGHTS_READY")

    themes, labeled = clustering.cluster(rows, cfg["max_themes"], cfg["seed"], llm)
    top3 = ranking.top_themes(themes, cfg["top_n"])
    fee = fee_detector.detect_fee_issue(labeled, cfg["min_fee_evidence"], llm)
    qs = quotes.select_quotes(labeled, top3, fee, cfg["quote_count"])
    gw.mark(run_id, "GENERATING")

    ok_links, checks = verify_links(
        cfg["official_sources"],
        timeout=int(cfg.get("source_verification", {}).get("timeout_seconds", 5)),
        mode=str(cfg.get("source_verification", {}).get("mode", "offline")),
    )
    links, flag = choose_links(cfg, fee.key, ok_links)
    expl_text, flag = generate_explainer(
        {
            "status": fee.status,
            "name": fee.name,
            "key": fee.key,
            "misunderstanding": fee.misunderstanding,
        },
        links,
        str(run_date),
        cfg,
        llm,
        flag=flag,
    )
    pulse_text = generate_pulse(
        {
            "top_3": [t.theme_name for t in top3],
            "themes": [t.__dict__ for t in top3],
            "quotes": [q.__dict__ for q in qs],
            "observation": derive_observation(themes, fee),
            "fee_issue": fee.__dict__,
        },
        window,
        cfg["max_pulse_words"],
        llm,
    )

    doc_payload = {
        "date": str(run_date),
        "top_themes": [
            {
                "theme": t.theme_name,
                "review_count": t.review_count,
                "share_pct": t.share_pct,
                "sentiment": t.sentiment,
            }
            for t in top3
        ],
        "weekly_pulse": pulse_text,
        "identified_fee_issue": f"{fee.name}: {fee.misunderstanding}",
        "explanation_bullets": [
            line.lstrip("- ").strip()
            for line in expl_text.splitlines()
            if line.strip().startswith("-")
        ],
        "source_links": links[: cfg["source_links_count"]],
    }
    email_payload = {
        "subject": f"Weekly Product Pulse + Customer Clarification — {doc_payload['date']}",
        "body": pulse_text + "\n\n--- Reusable support snippet ---\n" + expl_text,
        "auto_send": False,
    }

    gw.mark(run_id, "VALIDATING")
    report = validate_all(
        {
            "insights": {
                "themes": [t.__dict__ for t in themes],
                "top_3": [t.theme_name for t in top3],
                "quotes": [q.__dict__ for q in qs],
                "fee_issue": fee.__dict__,
            },
            "pulse": {"text": pulse_text},
            "explainer": {
                "text": expl_text,
                "bullets": doc_payload["explanation_bullets"],
                "source_links": doc_payload["source_links"],
                "flag": flag,
            },
            "doc_payload": doc_payload,
            "email_payload": email_payload,
        },
        cfg,
        rows,
    )

    d = artifacts.run_dir(run_id)
    artifacts.write_json(d / "link_checks.json", checks)
    artifacts.write_json(
        d / "insights.json",
        {
            "run_id": run_id,
            "window": window,
            "total_reviews": window["total_reviews"],
            "substantive_reviews": window["substantive_reviews"],
            "themes": [t.__dict__ for t in themes],
            "top_3": [t.theme_name for t in top3],
            "quotes": [q.__dict__ for q in qs],
            "fee_issue": fee.__dict__,
        },
    )
    outputs = {
        "run_id": run_id,
        "run_date": str(run_date),
        "weekly_pulse": pulse_text,
        "pulse_word_count": count_words(pulse_text),
        "explainer": expl_text,
        "explanation_bullets": doc_payload["explanation_bullets"],
        "source_links": links[: cfg["source_links_count"]],
        "verification_flag": flag,
        "identified_fee_issue": doc_payload["identified_fee_issue"],
    }
    artifacts.write_json(d / "outputs.json", outputs)
    writable_path(d / "pulse.md").write_text(pulse_text, encoding="utf-8")
    writable_path(d / "explainer.md").write_text(expl_text, encoding="utf-8")

    manifest = artifacts.make_manifest(
        run_id,
        window,
        {
            "total_reviews": window["total_reviews"],
            "substantive_reviews": window["substantive_reviews"],
        },
        cfg,
        llm,
    )
    artifacts.write_manifest(d / "manifest.json", manifest)

    if not report.ok:
        artifacts.write_json(
            d / "validation_failed.json",
            {"ok": False, "errors": report.errors, "warnings": report.warnings},
        )
        gw.mark(run_id, "FAILED")
        audit.log("validation_failed", run_id, errors=report.errors)
        return run_id, None, report

    audit.log("validation_passed", run_id, warnings=report.warnings)
    preview = {
        "run_id": run_id,
        "artifact_version": 1,
        "doc_payload": doc_payload,
        "email_payload": email_payload,
        "warnings": list(report.warnings) + ([flag] if flag else []),
    }
    artifacts.write_json(d / "preview.json", preview)
    artifacts.write_json(d / "preview.v1.json", preview)
    gw.mark(run_id, "AWAITING_APPROVAL")
    audit.log("approval_requested", run_id, version=1)
    return run_id, preview, report


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 8 — top-level generation pipeline")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--csv", default="groww_reviews.csv")
    parser.add_argument("--today", default=None, help="YYYY-MM-DD anchor")
    parser.add_argument("--approve", action="store_true", help="enter interactive approval after preview")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    today = date.fromisoformat(args.today) if args.today else None
    run_id, preview, report = generate(cfg, args.csv, today=today)

    print("Phase 8 — Generate")
    print(f"  Run id:           {run_id}")
    print(f"  Validation:       {'PASS' if report.ok else 'FAIL'}")
    if not report.ok:
        for err in report.errors:
            print(f"    ! {err}")
        return 1

    from .ui.preview import render

    print()
    print(render(preview))
    print(f"Run id: {run_id}")
    print("Next: python -m src.ui.cli --run-id " + run_id)

    if args.approve:
        from .ui.cli import approve_loop

        gw = Gateway(cfg)
        gw.mark(run_id, "AWAITING_APPROVAL")
        approve_loop(run_id, preview, gw, cfg, version=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
