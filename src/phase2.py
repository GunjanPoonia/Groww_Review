"""Phase 2 runner — Review Intelligence Engine.

Consumes Phase 1's cleaned rows, produces bounded themes, top 3, three verbatim
quotes and one review-derived fee issue, and persists ``insights.json`` under
``artifacts/runs/<run_id>/``. Nothing is written to ``store/``.

Run from the repository root::

    python -m src.phase2 --csv groww_reviews.csv --config config.yaml
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .artifacts import run_dir
from .clustering import cluster
from .fee_detector import detect_fee_issue, tally_fee_patterns
from .llm import LLMClient
from .models import Review
from .phase1 import load_config, run_phase1
from .quotes import select_quotes
from .ranking import top_themes


def build_insights(cfg: dict, rows: list[Review], window: dict, run_id: str) -> tuple[dict, dict]:
    """Run the intelligence engine on already-cleaned rows.

    Returns (insights_dict, details_dict). ``details`` holds the labelled rows
    and tallies for audit/tests; it is not written to the doc payload.
    """
    llm = LLMClient(cfg)
    themes, labeled = cluster(rows, cfg["max_themes"], cfg["seed"], llm)
    ranked = top_themes(themes, cfg["top_n"])

    tallies = tally_fee_patterns(labeled)
    fee = detect_fee_issue(labeled, cfg["min_fee_evidence"], llm, tallies)

    # Link the detected fee issue to the theme carrying its evidence quotes.
    by_id = {r.review_id: r for r in labeled}
    fee.theme_id = next(
        (
            by_id[i].theme_id
            for i in fee.example_quote_ids
            if i in by_id and by_id[i].theme_id and by_id[i].theme_id != "noise"
        ),
        None,
    )
    quotes = select_quotes(labeled, ranked, fee, cfg["quote_count"])

    insights = {
        "run_id": run_id,
        "window": window,
        "total_reviews": window["total_reviews"],
        "substantive_reviews": window["substantive_reviews"],
        "themes": [asdict(t) for t in themes],
        "top_3": [t.theme_name for t in ranked],
        "quotes": [asdict(q) for q in quotes],
        "fee_issue": asdict(fee),
        "fee_tallies": {k: len(v) for k, v in tallies.items()},
    }
    details = {"themes": themes, "ranked": ranked, "labeled_rows": labeled, "fee": fee}
    return insights, details


def run_phase2(
    csv_path: str | Path = "groww_reviews.csv",
    config_path: str | Path = "config.yaml",
    today: str | None = None,
    run_id: str | None = None,
) -> tuple[str, dict, dict, Path]:
    cfg = load_config(config_path)
    rows, window, _phase1_stats = run_phase1(csv_path, config_path, today)
    run_id = run_id or "run_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:4]
    insights, details = build_insights(cfg, rows, window, run_id)

    out_dir = run_dir(run_id)
    path = out_dir / "insights.json"
    path.write_text(
        json.dumps(insights, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
    )
    return run_id, insights, details, path


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 2 — Review Intelligence Engine")
    parser.add_argument("--csv", default="groww_reviews.csv")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--today", default=None, help="window end date YYYY-MM-DD")
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args(argv)

    run_id, insights, details, path = run_phase2(args.csv, args.config, args.today, args.run_id)
    fee = insights["fee_issue"]

    print("Phase 2 — Review Intelligence Engine")
    print(f"  Run id:               {run_id}")
    print(f"  Substantive reviews:  {insights['substantive_reviews']} / {insights['total_reviews']}")
    print(f"  Themes:               {len(insights['themes'])} (cap {len(insights['themes']) <= 5})")
    for t in insights["themes"]:
        print(f"    {t['theme_id']:>3}  {t['review_count']:>5} reviews  {t['share_pct']:>5}%  {t['theme_name']}")
    print("  Top 3 (by negative volume):")
    for i, name in enumerate(insights["top_3"], 1):
        print(f"    {i}. {name}")
    print(f"  Quotes:               {len(insights['quotes'])} (all verbatim)")
    for q in insights["quotes"]:
        flat = " ".join(q["text"].split())
        print(f"    [{q['review_id']}] {q['source']} {q['date']} | {flat[:90]}")
    print(f"  Fee issue:            {fee['name']} [{fee['key']}] status={fee['status']}")
    print(f"  Evidence count:       {fee['evidence_count']} | quote IDs: {fee['example_quote_ids']}")
    print(f"  Fee theme:            {fee['theme_id']}")
    print(f"  Fee tallies:          {insights['fee_tallies']}")
    print(f"  insights.json:        {path}")
    print("  store/: untouched (no Notes/Doc, email or audit writes in Phase 2).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
