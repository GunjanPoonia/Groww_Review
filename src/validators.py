"""Phase 4 — Validation / Guardrail Chain.

Every PRD limit and safety rule is checked here, in one place, before any
preview or commit payload may be produced. Any error makes ``ok=False``.
"""
from __future__ import annotations

import re

from .models import ValidationReport, Review

DOC_KEYS = {
    "date",
    "top_themes",
    "weekly_pulse",
    "identified_fee_issue",
    "explanation_bullets",
    "source_links",
}
EMAIL_PREFIX = "Weekly Product Pulse + Customer Clarification — "
BANNED_TONE_WORDS = ("best", "cheapest", "unbeatable", "obviously", "guaranteed", "you should")
LAST_CHECKED_RE = re.compile(r"^Last checked: \d{4}-\d{2}-\d{2}$", re.MULTILINE)


def validate_all(artifacts: dict, cfg: dict, rows: list[Review]) -> ValidationReport:
    """Validate assembled Phase 2–3 artifacts plus the prospective payloads."""
    errors: list[str] = []
    warnings: list[str] = []
    ins = artifacts.get("insights", {})
    pulse = artifacts.get("pulse", {})
    expl = artifacts.get("explainer", {})

    # Theme / quote counts (FR-1.3, FR-1.5, FR-1.6; NFR-1)
    if len(ins.get("themes", [])) > cfg["max_themes"]:
        errors.append("themes > 5")
    if len(ins.get("top_3", [])) != cfg["top_n"]:
        errors.append("top_3 != 3")
    if len(ins.get("quotes", [])) != cfg["quote_count"]:
        errors.append("quotes != 3")

    # Quote fidelity and traceability (FR-1.6, NFR-2, NFR-3)
    by_id = {r.review_id: r.review_text for r in rows}
    for q in ins.get("quotes", []):
        if by_id.get(q.get("review_id")) != q.get("text"):
            errors.append(f"quote mismatch: {q.get('review_id')}")
        if not q.get("source_url"):
            errors.append(f"missing source_url: {q.get('review_id')}")

    # Pulse length (FR-2.1)
    from .pulse import count_words

    if count_words(str(pulse.get("text", ""))) > cfg["max_pulse_words"]:
        errors.append("pulse > 250 words")

    # Explainer shape (FR-3.2, FR-3.5)
    bullets = expl.get("bullets", [])
    if not (1 <= len(bullets) <= cfg["max_explainer_bullets"]):
        errors.append("bullets out of range")
    if not LAST_CHECKED_RE.search(str(expl.get("text", ""))):
        errors.append("Last checked missing/malformed")

    # Official sources (FR-3.4, FR-3.6, ADR-05, IMP-06)
    links = expl.get("source_links", [])
    if any(u not in cfg["official_sources"] for u in links):
        errors.append("non-allowlisted URL")
    if len(links) > cfg["source_links_count"]:
        errors.append("too many links")
    if len(links) < cfg["source_links_count"]:
        if expl.get("flag") == "needs_source_verification":
            warnings.append("fewer than 2 verified links; flag set (IMP-06)")
        else:
            errors.append("fewer than 2 links without verification flag")
    if expl.get("flag") == "needs_source_verification":
        warning = "source links unverified; flag set (IMP-06)"
        if warning not in warnings:
            warnings.append(warning)

    # Fee issue must be derived from reviews (FR-1.7, FR-1.8)
    fee = ins.get("fee_issue", {})
    if fee.get("status") == "detected":
        ids = fee.get("example_quote_ids", [])
        if not ids or not all(i in by_id for i in ids):
            errors.append("fee issue not evidence-backed")
        if fee.get("evidence_count", 0) < cfg["min_fee_evidence"]:
            errors.append("fee evidence below threshold")
    elif fee.get("status") != "none_detected":
        errors.append("fee issue status invalid")

    # Exact doc payload contract (FR-4.4)
    doc_payload = artifacts.get("doc_payload")
    if doc_payload is not None:
        if set(doc_payload) != DOC_KEYS:
            errors.append("doc payload keys differ from required six")
        if len(doc_payload.get("top_themes", [])) != cfg["top_n"]:
            errors.append("doc payload top_themes != 3")

    # Draft-only email (FR-4.5, FR-4.6)
    email = artifacts.get("email_payload", {})
    if not str(email.get("subject", "")).startswith(EMAIL_PREFIX):
        errors.append("email subject wrong")
    if email.get("auto_send") is not False:
        errors.append("auto_send must be false")

    # Neutral, facts-only tone (FR-3.3, NFR-7)
    lowered = str(expl.get("text", "")).lower()
    for banned in BANNED_TONE_WORDS:
        if banned in lowered:
            errors.append(f"non-neutral tone: {banned}")

    return ValidationReport(ok=not errors, errors=errors, warnings=warnings)
