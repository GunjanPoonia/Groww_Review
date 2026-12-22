"""Phase 1 runner — Review & Data Cleaning.

Reads the public reviews CSV, validates the schema, applies the rolling window,
derives normalized text and flags noise rows. This phase is READ-ONLY with
respect to ``store/`` — it never writes to the Notes/Doc, email or audit stores.

Run from the repository root::

    python -m src.phase1 --csv groww_reviews.csv --config config.yaml
    python -m src.phase1 --write-artifacts          # also dump cleaned rows
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import yaml

from .ingest import load_and_validate
from .models import Review
from .normalize import window_and_normalize
from .paths import input_path, writable_path


def load_config(path: str | Path = "config.yaml") -> dict:
    """Load config.yaml and validate the Phase 1-relevant limits."""
    with open(input_path(path), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if not isinstance(cfg, dict):
        raise ValueError("config.yaml must contain a mapping")
    weeks = cfg.get("window_weeks")
    if not isinstance(weeks, int) or not 8 <= weeks <= 12:
        raise ValueError("window_weeks must be an integer between 8 and 12")
    return cfg


def anchor_date(rows: list[Review], override: str | None = None) -> date:
    """Choose the rolling-window end date.

    Default is the most recent review date (reproducible for a fixed CSV);
    ``--today YYYY-MM-DD`` overrides it with the actual run date.
    """
    if override:
        return date.fromisoformat(override)
    return date.fromisoformat(max(r.date for r in rows))


def run_phase1(
    csv_path: str | Path = "groww_reviews.csv",
    config_path: str | Path = "config.yaml",
    today: str | None = None,
) -> tuple[list[Review], dict, dict]:
    """Execute Phase 1 and return (clean_rows, window_info, phase1_stats)."""
    cfg = load_config(config_path)
    raw_rows, ingest_stats = load_and_validate(str(input_path(csv_path)))
    anchor = anchor_date(raw_rows, today)
    kept, window = window_and_normalize(raw_rows, cfg["window_weeks"], anchor)

    # NFR-3 / Phase 1 exit check: raw review text must be byte-identical.
    raw_by_id = {r.review_id: r.review_text for r in raw_rows}
    mismatches = [r.review_id for r in kept if r.review_text != raw_by_id[r.review_id]]
    if mismatches:
        raise AssertionError(f"review_text mutated for: {mismatches[:5]}")

    stats = {
        "ingest": ingest_stats,
        "anchor_date": anchor.isoformat(),
        "window": window,
    }
    return kept, window, stats


def write_artifacts(
    rows: list[Review], window: dict, stats: dict, out_dir: str | Path = "artifacts/phase1"
) -> Path:
    """Optional dump of cleaned rows; only ever writes under artifacts/."""
    d = writable_path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    with (d / "cleaned_reviews.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(
                json.dumps(
                    {
                        "review_id": r.review_id,
                        "source": r.source,
                        "date": r.date,
                        "rating": r.rating,
                        "review_text": r.review_text,
                        "source_url": r.source_url,
                        "normalized_text": r.normalized_text,
                        "is_noise": r.is_noise,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
    summary = {
        "anchor_date": stats.get("anchor_date", "unknown"),
        "ingest": stats.get("ingest", {}),
        "window": window,
        "rows_written": len(rows),
        "note": "read-only phase: store/ untouched",
    }
    writable_path(d / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
    )
    return d


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def _preview(text: str, limit: int = 90) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 1 — Review & Data Cleaning")
    parser.add_argument("--csv", default="groww_reviews.csv")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--today", default=None, help="window end date YYYY-MM-DD")
    parser.add_argument("--write-artifacts", action="store_true")
    parser.add_argument("--sample", type=int, default=3, help="rows shown per sample group")
    args = parser.parse_args(argv)

    rows, window, stats = run_phase1(args.csv, args.config, args.today)
    ing = stats["ingest"]

    print("Phase 1 — Review & Data Cleaning")
    print(f"  CSV:              {args.csv}")
    print(f"  Anchor date:      {stats['anchor_date']}")
    print(f"  Window:           {window['window_start']} → {window['window_end']}")
    print(
        "  Ingestion:        "
        f"read={ing['read']} valid={ing['valid']} deduped={ing['deduped']} "
        f"empty_text={ing['empty_text']} bad_date={ing['bad_date']} bad_rating={ing['bad_rating']}"
    )
    print(
        f"  After window:     total={window['total_reviews']} "
        f"substantive={window['substantive_reviews']} noise={window['noise_reviews']} "
        f"last7={window['last7_reviews']}"
    )
    print(f"  Observed dates:   {window['observed_start']} → {window['observed_end']}")
    print("  review_text:      verbatim (byte-for-byte check passed)")

    substantive = [r for r in rows if not r.is_noise][: args.sample]
    noise = [r for r in rows if r.is_noise][: args.sample]
    print(f"\n  Sample substantive rows ({len(substantive)}):")
    for r in substantive:
        print(f"    [{r.review_id}] {r.rating}★ {r.date} | {_preview(r.review_text)}")
    print(f"\n  Sample noise rows ({len(noise)}):")
    for r in noise:
        print(f"    [{r.review_id}] {r.rating}★ {r.date} | {_preview(r.review_text)!r}")

    if args.write_artifacts:
        d = write_artifacts(rows, window, stats)
        print(f"\n  Artifacts written: {d / 'cleaned_reviews.jsonl'} and summary.json")
    print("\n  store/: untouched (no Notes/Doc, email or audit writes in Phase 1).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
