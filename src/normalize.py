"""Phase 1 — Step 2: windowing, derived text and noise detection.

FR-1.2 / PRD §4.3: apply an 8–12 week rolling window, build ``normalized_text``
for clustering/keyword detection while leaving ``review_text`` untouched, and
flag low-signal rows as ``is_noise`` so they are never clustered or quoted.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from .models import Review

URL_RE = re.compile(r"https?://\S+")
# Covers astral emoji plus BMP symbols (e.g. ❤ U+2764), variation selectors and ZWJ.
EMOJI_RE = re.compile("[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f\u200d]", re.UNICODE)
WORD_RE = re.compile(r"[A-Za-z\u0900-\u097F]+")


def is_noise(text: str) -> bool:
    """True for reviews too short or non-lexical to be useful (e.g. 'good', '👍')."""
    cleaned = URL_RE.sub("", EMOJI_RE.sub("", text)).strip()
    return len(cleaned) < 12 or len(WORD_RE.findall(cleaned)) < 4


def window_and_normalize(
    rows: list[Review], weeks: int, today: date
) -> tuple[list[Review], dict]:
    """Filter to the rolling window and return cleaned rows + window info.

    Window edges are inclusive. ``weeks`` must be between 8 and 12.
    """
    if not 8 <= weeks <= 12:
        raise ValueError("window_weeks must be 8–12")

    start = today - timedelta(weeks=weeks)
    kept: list[Review] = []
    for r in rows:
        d = date.fromisoformat(r.date)
        if not (start <= d <= today):
            continue

        normalized = URL_RE.sub(" ", EMOJI_RE.sub(" ", r.review_text)).lower()
        normalized = re.sub(r"\s+", " ", normalized).strip()

        kept.append(
            Review(
                review_id=r.review_id,
                source=r.source,
                date=r.date,
                rating=r.rating,
                review_text=r.review_text,  # RAW — never normalized
                source_url=r.source_url,
                normalized_text=normalized,
                is_noise=is_noise(r.review_text),
                theme_id=r.theme_id,
            )
        )

    if not kept:
        raise ValueError("No reviews fall inside the configured window")

    last7 = (today - timedelta(days=7)).isoformat()
    info = {
        "window_start": start.isoformat(),
        "window_end": today.isoformat(),
        "observed_start": min(r.date for r in kept),
        "observed_end": max(r.date for r in kept),
        "total_reviews": len(kept),
        "substantive_reviews": sum(not r.is_noise for r in kept),
        "noise_reviews": sum(r.is_noise for r in kept),
        "last7_reviews": sum(r.date >= last7 for r in kept),
    }
    return kept, info
