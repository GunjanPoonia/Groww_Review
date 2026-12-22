"""Write-capable MCP adapters (Phases 6–7).

Only the audit, notes and draft adapters exist. Document writes are append-only
and email writes are draft-only; every call is gated by the approval registry.
"""
