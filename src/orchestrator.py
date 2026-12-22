"""Phase 7 — Commit orchestrator.

A token must be authorized for both registered capabilities before any adapter
is reached. The exact Phase 5 preview payload is the only commit source; no
content is regenerated or paraphrased here.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jsonschema

from .adapters import audit, email, notes
from .adapters.base import assert_capability, capability_names
from .gateway import Gateway, GateDenied
from .mcp_schemas import EMAIL_CREATE_SCHEMA
from .paths import resolve_run_dir

CAPABILITIES = capability_names()


def preview_path(run_id: str, version: int) -> Path:
    """Resolve the immutable preview for ``version``.

    Precomputed Phase 5 runs use the canonical ``preview.json`` (version 1).
    Versioned ``preview.vN.json`` files are supported for future edited runs.
    """
    base = resolve_run_dir(run_id)
    versioned = base / f"preview.v{version}.json"
    if versioned.is_file():
        return versioned
    canonical = base / "preview.json"
    if version == 1 and canonical.is_file():
        return canonical
    raise FileNotFoundError(
        f"no preview artifact for run_id={run_id!r} version={version}"
    )


def _successful_results(run_id: str, token_id: str) -> dict[str, str]:
    """Capability results already recorded for this token (retry support)."""
    found: dict[str, str] = {}
    for event in audit.read_events(run_id):
        if (
            event.get("event") == "tool_called"
            and event.get("ok") is True
            and event.get("token_id") == token_id
            and event.get("capability") in CAPABILITIES
            and event.get("result")
        ):
            found[event["capability"]] = str(event["result"])
    return found


def _validate_preview(run_id: str, version: int) -> tuple[dict, dict]:
    path = preview_path(run_id, version)
    preview = json.loads(path.read_text(encoding="utf-8"))
    if preview.get("run_id") != run_id or int(preview.get("artifact_version", -1)) != version:
        raise GateDenied("stale preview artifact")

    doc_payload = preview["doc_payload"]
    email_payload = preview["email_payload"]
    if email_payload.get("auto_send") is not False:
        raise ValueError("auto_send must be false")
    try:
        jsonschema.validate(email_payload, EMAIL_CREATE_SCHEMA)
    except jsonschema.ValidationError as exc:
        raise ValueError(str(exc)) from exc
    return doc_payload, email_payload


def commit(run_id: str, version: int, token, gateway: Gateway) -> dict:
    """Execute the two approved capabilities and return their results."""
    for capability in CAPABILITIES:
        assert_capability(capability)

    if gateway.state(run_id) == "DONE":
        raise GateDenied("single-use token exhausted (IMP-08)")

    for capability in CAPABILITIES:
        gateway.authorize(token, capability, run_id, version)

    doc_payload, email_payload = _validate_preview(run_id, version)

    allow_retry = gateway.state(run_id) == "PARTIAL_FAILURE"
    gateway.consume(token, allow_retry=allow_retry)

    previous = _successful_results(run_id, token.token_id) if allow_retry else {}
    results: dict[str, dict] = {
        name: {"ok": True, "result": value, "retried": True}
        for name, value in previous.items()
    }

    jobs: list[tuple[str, object, tuple]] = []
    if "notes.append_entry" not in previous:
        jobs.append(
            ("notes.append_entry", notes.append_entry, (doc_payload,))
        )
    if "email.create_draft" not in previous:
        jobs.append(
            (
                "email.create_draft",
                email.create_draft,
                (email_payload["subject"], email_payload["body"]),
            )
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {
            name: executor.submit(func, *args)
            for name, func, args in jobs
        }
        for name, future in futures.items():
            try:
                result = future.result()
                results[name] = {"ok": True, "result": result}
                audit.log(
                    "tool_called",
                    run_id,
                    capability=name,
                    ok=True,
                    result=result,
                    approver=token.approver,
                    token_id=token.token_id,
                )
            except Exception as exc:  # one adapter failure must not hide the other
                results[name] = {"ok": False, "error": str(exc)}
                audit.log(
                    "tool_called",
                    run_id,
                    capability=name,
                    ok=False,
                    error=str(exc),
                    approver=token.approver,
                    token_id=token.token_id,
                )

    if not all(results.get(name, {}).get("ok") for name in CAPABILITIES):
        gateway.mark(run_id, "PARTIAL_FAILURE")
        audit.log(
            "commit_partial_failure",
            run_id,
            results=results,
            approver=token.approver,
            token_id=token.token_id,
        )
        return results

    gateway.mark(run_id, "DONE")
    audit.log(
        "commit_done",
        run_id,
        doc_entry_id=results["notes.append_entry"]["result"],
        draft_id=results["email.create_draft"]["result"],
        approver=token.approver,
        token_id=token.token_id,
    )
    return results
