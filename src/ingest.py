"""Phase 1 — Step 1: strict CSV ingestion and validation (FR-1.1).

Reads the public reviews CSV, validates the exact six-column schema, removes
duplicates/invalid rows, and returns ``Review`` objects with RAW text intact.
"""
from __future__ import annotations

import csv
from datetime import date

from .models import Review

REQUIRED = {"review_id", "source", "date", "rating", "review_text", "source_url"}


class SchemaError(ValueError):
    """Raised when the CSV header does not match the required schema."""


def load_and_validate(path: str) -> tuple[list[Review], dict]:
    """Load *path* into validated Review rows plus ingestion counters.

    Counters: read, deduped, empty_text, bad_date, bad_rating, valid.
    """
    stats = {
        "read": 0,
        "deduped": 0,
        "empty_text": 0,
        "bad_date": 0,
        "bad_rating": 0,
        "valid": 0,
    }
    seen: set[str] = set()
    rows: list[Review] = []

    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = set(reader.fieldnames or [])
        missing, extra = REQUIRED - fields, fields - REQUIRED
        if missing or extra:
            raise SchemaError(
                f"missing={sorted(missing)} extra={sorted(extra)}; expected={sorted(REQUIRED)}"
            )

        for raw in reader:
            stats["read"] += 1

            review_id = str(raw.get("review_id") or "").strip()
            if not review_id or review_id in seen:
                stats["deduped"] += 1
                continue
            seen.add(review_id)

            # Preserve raw text byte-for-byte (including embedded newlines,
            # quotes, emoji and Hinglish). Only check that it is non-empty.
            text = raw.get("review_text")
            if text is None or not text.strip():
                stats["empty_text"] += 1
                continue

            date_str = str(raw.get("date") or "").strip()
            try:
                date.fromisoformat(date_str)
            except ValueError:
                stats["bad_date"] += 1
                continue

            try:
                rating = int(str(raw.get("rating") or "").strip())
                if rating not in (1, 2, 3, 4, 5):
                    raise ValueError
            except ValueError:
                stats["bad_rating"] += 1
                continue

            rows.append(
                Review(
                    review_id=review_id,
                    source=str(raw.get("source") or "").strip(),
                    date=date_str,
                    rating=rating,
                    review_text=text,
                    source_url=str(raw.get("source_url") or "").strip(),
                )
            )
            stats["valid"] += 1

    return rows, stats
