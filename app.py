"""Vercel-friendly FastAPI entrypoint for precomputed Groww review runs.

The pipeline (Phases 1–5) runs locally/offline. Vercel serves the committed
run artifacts and exposes validation, preview, approval and draft-only commit
endpoints. All runtime writes (audit, token, notes, drafts) go to the ephemeral
writable directory (``/tmp`` on Vercel), never to the read-only bundle.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel

from src import paths
from src.adapters import audit
from src.gateway import GateDenied, Gateway
from src.models import ApprovalToken
from src.orchestrator import commit as commit_run
from src.paths import writable_path
from src.phase1 import load_config
from src.phase6 import run_phase6
from src.ui.preview import render
from src.ui.web import HTML

CONFIG_PATH = "config.yaml"

app = FastAPI(
    title="Groww Review Pulse API",
    version="1.0.0",
    description="Precomputed run artifacts with gated, draft-only commit.",
)


class ApprovalRequest(BaseModel):
    approver: str | None = None
    reject: bool = False
    reason: str = ""


class TokenPayload(BaseModel):
    token_id: str
    run_id: str
    artifact_version: int
    approver: str
    approved_at: str
    scope: list[str]
    expires_at: str
    single_use: bool = True
    used: bool = False
    retry_count: int = 0


class CommitRequest(BaseModel):
    token: TokenPayload


def _run_dir(run_id: str) -> Path:
    try:
        return paths.resolve_run_dir(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"missing {path.name}") from exc


def _gateway_for_commit(run_id: str, token: ApprovalToken) -> Gateway:
    """Rebuild gateway and token state from the ephemeral audit trail."""
    events = audit.read_events(run_id)
    matching = [
        event
        for event in events
        if event.get("event") == "approval_granted"
        and event.get("token_id") == token.token_id
    ]
    if not matching:
        raise HTTPException(status_code=403, detail="approval not found for token")

    if any(
        event.get("event") == "commit_done"
        and event.get("token_id") == token.token_id
        for event in events
    ):
        raise HTTPException(
            status_code=403, detail="single-use token exhausted (IMP-08)"
        )

    partials = [
        event
        for event in events
        if event.get("event") == "commit_partial_failure"
        and event.get("token_id") == token.token_id
    ]
    if len(partials) >= 2:
        raise HTTPException(
            status_code=403, detail="single-use token exhausted (IMP-08)"
        )

    # Audit is authoritative: a caller cannot reset usage by reposting the
    # original token payload after a partial failure.
    token.used = bool(partials)
    token.retry_count = len(partials)

    gateway = Gateway(load_config(CONFIG_PATH))
    if partials:
        gateway.mark(run_id, "PARTIAL_FAILURE")
    else:
        gateway.mark(run_id, "COMMITTING")
    return gateway


@app.get("/", tags=["meta"], response_class=HTMLResponse)
def root() -> str:
    """Human-readable dashboard for the precomputed run preview + approval gate."""
    return HTML


@app.get("/api/info", tags=["meta"])
def api_info() -> dict:
    return {
        "service": "groww-review-pulse",
        "mode": "precomputed-runs",
        "docs": "/docs",
        "endpoints": [
            "/api/health",
            "/api/runs",
            "/api/runs/{run_id}/preview",
            "/api/runs/{run_id}/approval",
            "/api/runs/{run_id}/commit",
        ],
    }


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {
        "status": "ok",
        "vercel": paths.is_vercel(),
        "runtime_root": str(paths.runtime_root()),
        "bundled_runs": len(paths.api_ready_runs()),
        "writable_runtime_only": paths.is_vercel(),
    }


@app.get("/api/runs", tags=["runs"])
def list_runs() -> dict:
    runs = [p.name for p in paths.api_ready_runs()]
    return {"runs": runs, "count": len(runs)}


@app.get("/api/runs/{run_id}", tags=["runs"])
def run_summary(run_id: str) -> dict:
    run_dir = _run_dir(run_id)
    validation = _read_json(run_dir / "validation_result.json")
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else None
    return {
        "run_id": run_id,
        "validation": validation,
        "manifest": manifest,
        "preview_url": f"/api/runs/{run_id}/preview",
    }


@app.get("/api/runs/{run_id}/preview", tags=["runs"])
def get_preview(run_id: str) -> dict:
    """Return the exact Phase 5 preview payload (no regeneration)."""
    return _read_json(_run_dir(run_id) / "preview.json")


@app.get("/api/runs/{run_id}/preview.md", tags=["runs"], response_class=PlainTextResponse)
def get_preview_markdown(run_id: str) -> str:
    """Return the human-readable rendering of the exact preview payload."""
    return render(get_preview(run_id))


@app.get("/api/runs/{run_id}/audit", tags=["approval"])
def get_audit(run_id: str) -> dict:
    """Return ephemeral audit events for this run (empty after a cold start)."""
    return {
        "run_id": run_id,
        "ephemeral": paths.is_vercel(),
        "events": audit.read_events(run_id),
    }


@app.post("/api/runs/{run_id}/approval", tags=["approval"])
def request_approval(run_id: str, body: ApprovalRequest) -> dict:
    """Grant, reject, or leave pending an explicit approval decision."""
    _run_dir(run_id)  # 404 before any decision is recorded
    try:
        target, token, preview_allowed = run_phase6(
            run_id,
            CONFIG_PATH,
            approver=body.approver,
            reject=body.reject,
            reason=body.reason,
        )
    except GateDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not preview_allowed:
        raise HTTPException(
            status_code=409, detail="validation failed; no token issued"
        )

    status = "approved" if token else ("rejected" if body.reject else "pending")
    response = {
        "run_id": run_id,
        "status": status,
        "token": asdict(token) if token else None,
        "bundled_run_dir": str(target),
        "token_path": (
            str(writable_path(Path(target) / "approval_token.json")) if token else None
        ),
        "audit_events": audit.read_events(run_id),
    }
    return response


@app.post("/api/runs/{run_id}/commit", tags=["approval"])
def commit_approved_run(run_id: str, body: CommitRequest) -> dict:
    """Execute the two approved capabilities from the exact preview payload."""
    _run_dir(run_id)  # 404 before any decision is recorded
    token = ApprovalToken(**body.token.model_dump())
    gateway = _gateway_for_commit(run_id, token)

    try:
        results = commit_run(run_id, token.artifact_version, token, gateway)
    except GateDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    complete = all(results.get(name, {}).get("ok") for name in (
        "notes.append_entry",
        "email.create_draft",
    ))
    return {
        "run_id": run_id,
        "status": "done" if complete else "partial_failure",
        "results": results,
        "token": asdict(token),
        "audit_events": audit.read_events(run_id),
    }
