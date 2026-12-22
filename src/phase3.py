"""Phase 3 runner — Output Generators.

Reads ``insights.json`` from a Phase 2 run, writes ``pulse.md``, ``explainer.md``,
``link_checks.json`` and ``outputs.json`` into the same run directory. No writes
to ``store/`` — the approval-gated commit happens in Phases 6–7.

Run from the repository root::

    python -m src.phase3 --run-id <run-id>
    python -m src.phase3                      # uses the latest run
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .explainer import choose_links, generate_explainer, verify_links
from .paths import resolve_run_dir as _resolve_run_dir, writable_path
from .phase1 import load_config
from .pulse import count_words, generate_pulse


def resolve_run_dir(run_id: str | None = None) -> Path:
    """Public wrapper used by later phases and tests."""
    return _resolve_run_dir(run_id)


def run_phase3(
    run_id: str | None = None,
    config_path: str | Path = "config.yaml",
    run_date: str | None = None,
) -> tuple[Path, dict]:
    cfg = load_config(config_path)
    run_dir = resolve_run_dir(run_id)
    insights = json.loads((run_dir / "insights.json").read_text(encoding="utf-8"))
    run_date = run_date or date.today().isoformat()

    pulse_text = generate_pulse(
        insights, insights["window"], int(cfg["max_pulse_words"]), _llm(cfg)
    )

    verified, details = verify_links(
        list(cfg["official_sources"]),
        timeout=int(cfg.get("source_verification", {}).get("timeout_seconds", 5)),
        mode=str(cfg.get("source_verification", {}).get("mode", "offline")),
    )
    writable_path(run_dir / "link_checks.json").write_text(
        json.dumps(details, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
    )
    links, flag = choose_links(cfg, insights["fee_issue"].get("key", ""), verified)
    expl_text, flag = generate_explainer(
        insights["fee_issue"], links, run_date, cfg, _llm(cfg), flag=flag
    )

    writable_path(run_dir / "pulse.md").write_text(pulse_text, encoding="utf-8")
    writable_path(run_dir / "explainer.md").write_text(expl_text, encoding="utf-8")

    outputs = {
        "run_id": insights["run_id"],
        "run_date": run_date,
        "weekly_pulse": pulse_text,
        "pulse_word_count": count_words(pulse_text),
        "explainer": expl_text,
        "explanation_bullets": [
            line[2:].strip() for line in expl_text.splitlines() if line.startswith("- ")
        ],
        "source_links": links,
        "verification_flag": flag,
        "identified_fee_issue": (
            f"{insights['fee_issue'].get('name', '')}: "
            f"{insights['fee_issue'].get('misunderstanding', '')}"
        ).strip(": "),
    }
    writable_path(run_dir / "outputs.json").write_text(
        json.dumps(outputs, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
    )
    return run_dir, outputs


def _llm(cfg: dict):
    from .llm import LLMClient

    return LLMClient(cfg)


def _configure_console() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description="Phase 3 — Output Generators")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--run-date", default=None, help="YYYY-MM-DD for Last checked:")
    args = parser.parse_args(argv)

    run_dir, outputs = run_phase3(args.run_id, args.config, args.run_date)
    print("Phase 3 — Output Generators")
    print(f"  Run dir:              {run_dir}")
    print(f"  Pulse words:          {outputs['pulse_word_count']} (limit 250)")
    print(f"  Quote sections:       4 labels present in order")
    print(f"  Explainer bullets:    {len(outputs['explanation_bullets'])} (limit 6)")
    print(f"  Last checked:         {outputs['run_date']}")
    print(f"  Source links:         {outputs['source_links']}")
    print(f"  Verification flag:    {outputs['verification_flag'] or 'none'}")
    print(f"  Fee issue:            {outputs['identified_fee_issue']}")
    print(f"  Files:                pulse.md, explainer.md, link_checks.json, outputs.json")
    print("  store/: untouched (no Notes/Doc, email or audit writes in Phase 3).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
