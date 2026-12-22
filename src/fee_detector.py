"""Phase 2 — Step 4: evidence-first fee confusion detection (FR-1.7, FR-1.8).

Coinage rule (ADR-04): a fee issue is emitted only when enough real reviews
mention it and their ids resolve. No generic fee scenario may be substituted.
"""
from __future__ import annotations

import re

from .models import FeeIssue, Review
from .utils import parse_json_safe

FEE_PATTERNS = {
    "brokerage": r"brokerage|broker|₹\s*20|rs\.?\s*20|per order|intraday.{0,20}charge",
    "amc": r"annual maintenance|\bamc\b|maintenance charge",
    "hidden": r"hidden charge|extra charge|no hidden",
    "exit_load": r"exit load",
    "withdrawal": r"withdraw.{0,20}charge|charge.{0,20}withdraw",
    "taxes": r"\bgst\b|\bstt\b|dp charge",
}


def tally_fee_patterns(rows: list[Review]) -> dict[str, list[Review]]:
    """Return, for each fee category, the substantive reviews that mention it."""
    candidates = [
        r
        for r in rows
        if not r.is_noise
        and any(re.search(p, r.normalized_text, re.I) for p in FEE_PATTERNS.values())
    ]
    return {
        key: [r for r in candidates if re.search(pattern, r.normalized_text, re.I)]
        for key, pattern in FEE_PATTERNS.items()
    }


def detect_fee_issue(
    rows: list[Review], min_evidence: int, llm, tallies: dict[str, list[Review]] | None = None
) -> FeeIssue:
    tallies = tallies if tallies is not None else tally_fee_patterns(rows)
    key = max(tallies, key=lambda k: len(tallies[k]))
    matched = tallies[key]
    distinct_reviews = len({r.review_id for r in matched})

    if len(matched) < min_evidence or distinct_reviews < 3:
        return FeeIssue(
            key="none",
            name="none_detected",
            misunderstanding="",
            evidence_count=len(matched),
            status="none_detected",
            reason=f"below threshold: {len(matched)} mentions / {distinct_reviews} reviews",
        )

    samples = " | ".join(r.review_text[:200] for r in matched[:8])
    fallback = {
        "key": key,
        "misunderstanding": "Users are unclear about how this charge is applied.",
    }
    parsed = parse_json_safe(llm.complete("fee_classify", {"key": key, "samples": samples}), fallback)
    parsed_key = str(parsed.get("key") or key)
    if parsed_key not in FEE_PATTERNS:
        parsed_key = key  # never accept an unrecognised/LLM-invented category

    all_ids = {r.review_id for r in rows}
    ids = sorted(r.review_id for r in matched[:5])
    if not ids or not all(i in all_ids for i in ids):
        raise ValueError("Unresolvable example_quote_ids — refusing to emit fee issue")

    return FeeIssue(
        key=parsed_key,
        name=key.replace("_", " ").title(),  # tied to the dominant review evidence
        misunderstanding=str(parsed.get("misunderstanding") or fallback["misunderstanding"])[:300],
        evidence_count=len(matched),
        example_quote_ids=ids,
    )
