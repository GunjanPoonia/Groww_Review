"""Phase 6 — Approval Gateway.

No document/email write capability can be exercised without a token issued here.
Tokens are run-scoped, version-scoped, capability-scoped, time-limited and
single-use. Every grant, rejection and blocked call is written to the audit log.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from .adapters import audit
from .models import ApprovalToken


class GateDenied(Exception):
    """Raised whenever the gateway refuses an approval or capability call."""


class Gateway:
    """In-memory state machine for one or more runs."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.states: dict[str, str] = {}

    def mark(self, run_id: str, state: str) -> None:
        self.states[run_id] = state

    def state(self, run_id: str) -> str | None:
        return self.states.get(run_id)

    def prepare(self, run_id: str, version: int) -> None:
        """Mark a run as awaiting an explicit human decision."""
        self.mark(run_id, "AWAITING_APPROVAL")
        audit.log("approval_requested", run_id, version=version)

    def request_approval(self, run_id: str, version: int, approver: str) -> ApprovalToken:
        if self.states.get(run_id) != "AWAITING_APPROVAL":
            raise GateDenied("not awaiting approval")
        if not approver or not str(approver).strip():
            raise GateDenied("approver identity required")

        now = datetime.now(timezone.utc)
        ttl = int(self.cfg["approval"]["token_ttl_seconds"])
        token = ApprovalToken(
            token_id=f"appr_{uuid.uuid4()}",
            run_id=run_id,
            artifact_version=version,
            approver=str(approver).strip(),
            approved_at=now.isoformat(),
            scope=["notes.append_entry", "email.create_draft"],
            expires_at=(now + timedelta(seconds=ttl)).isoformat(),
        )
        self.mark(run_id, "COMMITTING")
        audit.log(
            "approval_granted",
            run_id,
            approver=token.approver,
            version=version,
            token_id=token.token_id,
            expires_at=token.expires_at,
        )
        return token

    def reject(self, run_id: str, approver: str, reason: str = "") -> None:
        audit.log(
            "approval_rejected",
            run_id,
            approver=approver,
            reason=reason,
        )
        self.mark(run_id, "AWAITING_APPROVAL")  # no token, no writes

    def authorize(
        self, token: ApprovalToken, capability: str, run_id: str, version: int
    ) -> bool:
        if token.run_id != run_id or token.artifact_version != version:
            self._block(token, capability, "stale token")
            raise GateDenied("stale token")
        if datetime.now(timezone.utc) > datetime.fromisoformat(token.expires_at):
            self._block(token, capability, "expired")
            raise GateDenied("expired token")
        if capability not in token.scope:
            self._block(token, capability, "out of scope")
            raise GateDenied("out of scope")
        return True

    def consume(self, token: ApprovalToken, *, allow_retry: bool = False) -> None:
        """Mark the token consumed; a partial commit allows exactly one retry."""
        limit = 2 if allow_retry else 1
        if token.used and token.retry_count >= limit:
            raise GateDenied("single-use token exhausted (IMP-08)")
        token.used = True
        token.retry_count += 1

    def _block(self, token: ApprovalToken, capability: str, reason: str) -> None:
        audit.log(
            "tool_blocked",
            token.run_id,
            capability=capability,
            reason=reason,
            token_id=token.token_id,
        )
