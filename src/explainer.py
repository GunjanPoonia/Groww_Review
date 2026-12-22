"""Phase 3 — Step 2: fee explainer generator (FR-3.1–FR-3.7, ADR-05).

Bullets come from a human-verified, time-bounded fact library whenever
possible; URLs come only from the configured official allowlist. Nothing here
is fabricated, and an unverified-link flag is propagated to the preview.
"""
from __future__ import annotations

from datetime import date

BANNED_TONE_WORDS = ("best", "cheapest", "unbeatable", "obviously", "guaranteed", "you should")


def days_since(verified_on: str, run_date: str) -> int:
    return (date.fromisoformat(run_date) - date.fromisoformat(verified_on)).days


def verify_links(allowlist: list[str], timeout: int = 5, mode: str = "offline") -> tuple[list[str], dict]:
    """Check allowlisted URLs; offline mode records a skip without network I/O."""
    verified: list[str] = []
    details: dict[str, str | int] = {}
    if mode == "offline":
        for url in allowlist:
            details[url] = "skipped: offline mode"
        return verified, details

    import requests  # lazy import keeps offline mode dependency-free

    for url in allowlist:
        try:
            resp = requests.head(url, allow_redirects=True, timeout=timeout)
            if resp.status_code >= 400:
                resp = requests.get(url, allow_redirects=True, timeout=timeout, stream=True)
            details[url] = resp.status_code
            if resp.status_code < 400:
                verified.append(url)
        except requests.RequestException as exc:
            details[url] = f"error: {type(exc).__name__}"
    return verified, details


def choose_links(
    cfg: dict, fee_key: str, verified: list[str]
) -> tuple[list[str], str | None]:
    """Choose up to two official links, fee-relevant ones first.

    Unverified allowlisted URLs may fill remaining slots (IMP-06) but the
    caller must surface ``needs_source_verification`` in that case.
    """
    count = int(cfg["source_links_count"])
    allowlist = list(cfg["official_sources"])
    preferred = list(cfg.get("fee_source_preference", {}).get(fee_key, allowlist))

    chosen = [u for u in preferred if u in verified][:count]
    if len(chosen) < count:
        for u in allowlist:
            if u in verified and u not in chosen:
                chosen.append(u)
            if len(chosen) == count:
                break
    if len(chosen) < count:
        for u in preferred + allowlist:
            if u in allowlist and u not in chosen:
                chosen.append(u)
            if len(chosen) == count:
                break

    flag = "needs_source_verification" if any(u not in verified for u in chosen) else None
    return chosen[:count], flag


def generate_explainer(
    fee_issue: dict,
    verified_links: list[str],
    run_date: str,
    cfg: dict,
    llm,
    flag: str | None = None,
) -> tuple[str, str | None]:
    if fee_issue.get("status") != "detected":
        return "", "skipped: no fee issue detected"

    facts = cfg.get("fee_fact_library", {}).get(fee_issue.get("key", ""))
    bullets: list[str] = []
    if facts and days_since(str(facts["verified_on"]), run_date) <= 30:
        bullets = [str(b) for b in facts.get("bullets", [])]
    else:
        raw = llm.complete(
            "explainer",
            {
                "issue": fee_issue.get("name", ""),
                "misunderstanding": fee_issue.get("misunderstanding", ""),
                "facts": [],
            },
        )
        bullets = [line.lstrip("- ").strip() for line in raw.splitlines() if line.strip().startswith("-")]
    if not bullets:
        bullets = ["Review the order-wise charge breakdown in the app before trading."]
        flag = "needs_source_verification"

    bullets = bullets[: int(cfg["max_explainer_bullets"])]
    links = list(verified_links)[: int(cfg["source_links_count"])]
    if flag is None and len(links) < int(cfg["source_links_count"]):
        flag = "needs_source_verification"

    body = "\n".join(f"- {b}" for b in bullets)
    body += f"\n\nLast checked: {run_date}\n\nSources:\n"
    body += "\n".join(f"{i}. {u}" for i, u in enumerate(links, 1))
    return body + "\n", flag
