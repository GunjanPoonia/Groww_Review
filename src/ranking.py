"""Phase 2 — Step 2: top-theme ranking (FR-1.5).

Default rule: most negative/low-rating reviews first, tie-broken by total
volume, then by theme id for full determinism.
"""
from __future__ import annotations

from .models import Theme


def top_themes(themes: list[Theme], n: int = 3) -> list[Theme]:
    return sorted(
        themes, key=lambda t: (-t.negative_count, -t.review_count, t.theme_id)
    )[:n]
