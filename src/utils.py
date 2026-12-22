"""Small shared helpers for the review workflow."""
from __future__ import annotations

import json
import re

_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


def parse_json_safe(text: str | None, fallback: dict) -> dict:
    """Parse a JSON object from LLM output, tolerating fences and prose.

    Returns *fallback* whenever parsing fails or the result is not an object.
    """
    if not isinstance(text, str) or not text.strip():
        return dict(fallback)
    candidate = text.strip()
    match = _JSON_BLOCK.search(candidate)
    if match:
        candidate = match.group(1)
    else:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start : end + 1]
    try:
        parsed = json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        return dict(fallback)
    return parsed if isinstance(parsed, dict) else dict(fallback)
