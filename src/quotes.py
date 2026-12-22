"""Phase 2 — Step 3: verbatim quote selection (FR-1.6, ADR-03, NFR-3).

The LLM never writes quote text. Candidates are real rows; ``text`` is copied
from ``Review.review_text`` byte-for-byte.
"""
from __future__ import annotations

import re

from .models import FeeIssue, Quote, Review, Theme

FEE_HINT = re.compile(r"charge|fee|brokerage|amc|hidden|withdraw", re.I)


def select_quotes(
    rows: list[Review], top3: list[Theme], fee_issue: FeeIssue, n: int = 3
) -> list[Quote]:
    by_theme = {t.theme_id: t.theme_name for t in top3}
    pool = [
        r
        for r in rows
        if not r.is_noise
        and 3 <= len(r.review_text.split()) <= 80
        and r.theme_id in by_theme
    ]

    def score(r: Review) -> float:
        s = 0.0
        if r.theme_id == getattr(fee_issue, "theme_id", None):
            s += 5
        if FEE_HINT.search(r.review_text):
            s += 3
        if r.rating <= 2:
            s += 2
        s += min(len(r.review_text.split()), 40) / 40
        return s

    ranked = sorted(pool, key=lambda r: (-score(r), r.review_id))

    # Prefer one quote per top theme, then fill any remaining slots by score.
    picked: list[Review] = []
    used_themes: set[str] = set()
    for r in ranked:
        if r.theme_id not in used_themes:
            picked.append(r)
            used_themes.add(r.theme_id)
        if len(picked) == n:
            break
    if len(picked) < n:
        seen_ids = {r.review_id for r in picked}
        for r in ranked:
            if r.review_id not in seen_ids:
                picked.append(r)
                seen_ids.add(r.review_id)
            if len(picked) == n:
                break

    if len(picked) != n:
        raise ValueError(f"Need {n} real quotes, found {len(picked)}")

    return [
        Quote(
            review_id=r.review_id,
            source=r.source,
            date=r.date,
            rating=r.rating,
            text=r.review_text,  # verbatim, retrieved by review_id
            source_url=r.source_url,
            theme=by_theme[r.theme_id],
        )
        for r in picked
    ]
