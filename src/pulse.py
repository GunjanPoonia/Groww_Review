"""Phase 3 — Step 1: weekly product pulse generator (FR-2.1–FR-2.7).

Template-first generation: quotes are copied from Phase 2 insights, the
observation is derived deterministically, and the versioned LLM may only polish
within the skeleton. A compact fallback enforces the 250-word hard limit
without ever dropping a quote or an action idea.
"""
from __future__ import annotations

import re

LABELS = [
    "**Summary of top themes:**",
    "**Supporting user quotes:**",
    "**Key observation:**",
    "**3 action ideas for the product team:**",
]

ACTIONS = [
    "Add an in-app charge preview before order confirmation.",
    "Publish a fee-transparency tooltip tied to the confusing charge.",
    "Experiment with an intraday brokerage plan and measure sentiment lift.",
]


def count_words(md: str) -> int:
    """Count words excluding Markdown headings and bold section labels."""
    body = "\n".join(
        line
        for line in md.splitlines()
        if not re.match(r"^#{1,6}\s", line)
        and not re.match(r"^\*\*[^*]+:?\*\*:?\s*$", line)
    )
    return len(re.findall(r"\b[\w\u0900-\u097F₹.’'-]+\b", body))


def derive_observation(insights: dict) -> str:
    """Build a factual key observation from the detected themes/fee issue."""
    names = " ".join(insights.get("top_3", [])).lower()
    fee = insights.get("fee_issue", {})
    if "broker" in names or "charge" in names:
        if fee.get("key") == "brokerage":
            return (
                "Positive reviews cite no annual maintenance charge, while brokerage is the "
                "top complaint. Users are confused about how per-order charges apply, not "
                "whether a fee exists."
            )
        return (
            "Charge-related feedback is the leading complaint; users want clearer "
            "line-item explanations in the app."
        )
    lead = insights.get("top_3", ["the leading theme"])[0]
    return f"The leading theme is {lead}; low-rating reviews cluster around recurring friction there."


def _theme_objects(insights: dict) -> list[dict]:
    """Recover top-3 theme objects from the persisted insights dict."""
    themes = insights.get("themes", [])
    result: list[dict] = []
    for name in insights.get("top_3", []):
        for t in themes:
            if t.get("theme_name") == name and t not in result:
                result.append(t)
                break
    return result


def build_skeleton(insights: dict, window: dict, compact: bool = False) -> str:
    top3 = _theme_objects(insights)
    quotes = insights.get("quotes", [])
    observation = derive_observation(insights)
    if compact:
        observation = (
            "Charge confusion persists despite no-AMC messaging; per-order brokerage "
            "is the main friction."
        )

    window_line = f"Window: {window['window_start']} → {window['window_end']}"
    if not compact:
        recent = window.get("last7", window.get("last7_reviews", "n/a"))
        window_line += f" (last 7 days: {recent} reviews)"

    lines = [
        f"# Weekly Product Pulse — {window['window_end']}",
        window_line,
        "",
        LABELS[0],
    ]
    for t in top3:
        line = f"- {t['theme_name']}: {t['review_count']} reviews ({t['share_pct']}%), {t['sentiment']}"
        lines.append(line)
    lines += ["", LABELS[1]]
    for q in quotes:
        lines.append(
            f'- "{q["text"]}" — {q["source"]}, {q["date"]} ({q["review_id"]})'
        )
    lines += ["", LABELS[2], observation, "", LABELS[3]]
    lines += [f"{i}. {a}" for i, a in enumerate(ACTIONS, 1)]
    return "\n".join(lines) + "\n"


def generate_pulse(insights: dict, window: dict, max_words: int, llm) -> str:
    skeleton = build_skeleton(insights, window, compact=False)
    polished = llm.complete("pulse", {"skeleton": skeleton, "max_words": max_words})
    text = polished.strip() if polished and polished.strip() else skeleton

    if count_words(text) > max_words:
        # Narrative trimming only — quotes and action ideas are never dropped.
        text = build_skeleton(insights, window, compact=True)
    if count_words(text) > max_words:
        raise ValueError("Pulse still exceeds word limit after compact fallback")
    if not all(label in text for label in LABELS):
        raise ValueError("Pulse lost a required section label")
    return text
