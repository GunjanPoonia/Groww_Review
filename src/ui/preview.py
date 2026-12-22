"""Render ``preview.json`` as the exact human-readable preview of a commit.

The renderer reads only the preview payload. It never rewrites, paraphrases,
reorders or regenerates the doc/email content — that is the Phase 5 contract.
"""
from __future__ import annotations

import json
from pathlib import Path


def load_preview(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _render_list(label: str, value: list) -> list[str]:
    lines = [f"{label}:"]
    for index, item in enumerate(value, 1):
        if isinstance(item, dict):
            lines.append(f"  [{index}]")
            lines.extend(f"    {k}: {v}" for k, v in item.items())
        else:
            lines.append(f"  - {item}")
    return lines


def render(preview: dict) -> str:
    """Return a text rendering of the exact payloads in ``preview``."""
    doc = preview["doc_payload"]
    email = preview["email_payload"]

    lines = [
        "Phase 5 — Commit Preview (exact payloads)",
        f"Run id:           {preview['run_id']}",
        f"Artifact version: {preview['artifact_version']}",
        "",
        "DOC PAYLOAD — exactly six keys",
    ]
    for key in (
        "date",
        "top_themes",
        "weekly_pulse",
        "identified_fee_issue",
        "explanation_bullets",
        "source_links",
    ):
        value = doc[key]
        if isinstance(value, list):
            lines.extend(_render_list(key, value))
        else:
            lines.append(f"{key}: {value}")
        lines.append("")

    lines += [
        "EMAIL PAYLOAD — draft only",
        f"subject:   {email['subject']}",
        f"auto_send: {str(email['auto_send']).lower()}",
        "body:",
        email["body"],
        "",
        "WARNINGS",
    ]
    warnings = preview.get("warnings", [])
    if warnings:
        lines.extend(f"  - {w}" for w in warnings)
    else:
        lines.append("  (none)")
    return "\n".join(lines).rstrip() + "\n"


def render_file(path: str | Path) -> str:
    return render(load_preview(path))
