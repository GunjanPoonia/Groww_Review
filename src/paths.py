"""Path resolution that works locally and on Vercel.

Locally, every path resolves against the repository root, so the CLI behavior
is unchanged. On Vercel, bundled artifacts are read from the deployment but
all writes are redirected to an ephemeral runtime directory (``/tmp`` by
default). This keeps precomputed runs immutable while avoiding writes to the
read-only deployment filesystem.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

_READY_NAMES = ("insights.json", "pulse.md", "explainer.md", "link_checks.json")
# API serves JSON preview/manifest/validation; markdown artifacts are optional.
_API_READY_NAMES = (
    "insights.json",
    "preview.json",
    "manifest.json",
    "validation_result.json",
)


def is_vercel() -> bool:
    """True when running inside a Vercel Function."""
    return bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))


def runtime_root() -> Path:
    """Writable root for this invocation."""
    override = os.getenv("GROWW_RUNTIME_DIR")
    if override:
        return Path(override)
    if is_vercel():
        return Path("/tmp/groww_reviews")
    return PROJECT_ROOT


def project_path(*parts: str | Path) -> Path:
    """Path inside the bundled deployment."""
    return PROJECT_ROOT.joinpath(*[Path(p) for p in parts])


def runtime_path(*parts: str | Path) -> Path:
    """Path inside the writable runtime directory."""
    return runtime_root().joinpath(*[Path(p) for p in parts])


def input_path(path: str | Path) -> Path:
    """Resolve an input file against cwd first, then the bundled project root."""
    p = Path(path)
    if p.is_absolute() or p.exists():
        return p
    return project_path(p)


def writable_path(path: str | Path) -> Path:
    """Redirect a project-relative write path to the writable runtime root.

    Absolute paths outside the project are returned unchanged (useful for
    tests and explicit temporary directories).
    """
    p = Path(path)
    if not p.is_absolute():
        p = project_path(p)
    try:
        relative = p.relative_to(PROJECT_ROOT)
    except ValueError:
        return p
    if not is_vercel():
        return PROJECT_ROOT / relative
    return runtime_root() / relative


def runs_root() -> Path:
    """Read-only root containing bundled, precomputed runs."""
    return project_path("artifacts", "runs")


def writable_runs_root() -> Path:
    """Writable root for runs created at runtime (usually unused on Vercel)."""
    return runtime_path("artifacts", "runs")


def _is_complete_rundir(path: Path) -> bool:
    return all((path / name).is_file() for name in _READY_NAMES)


def api_ready_runs() -> list[Path]:
    """Runs that have the full Phase 2–5 contract needed by the API."""
    root = runs_root()
    if not root.is_dir():
        return []
    return sorted(
        p for p in root.glob("run_*")
        if all((p / name).is_file() for name in _API_READY_NAMES)
    )


def resolve_run_dir(run_id: str | None = None) -> Path:
    """Find a run in bundled artifacts first, then in the writable runtime."""
    roots = (runs_root(), writable_runs_root())
    if run_id:
        for root in roots:
            candidate = root / run_id
            if (candidate / "insights.json").is_file():
                return candidate
        raise FileNotFoundError(f"no run found for run_id={run_id!r}")

    found: list[Path] = []
    for root in roots:
        if root.is_dir():
            found.extend(p for p in root.glob("run_*") if _is_complete_rundir(p))
    if not found:
        raise FileNotFoundError("no completed runs found — run the pipeline first")
    return max(found, key=lambda p: p.name)
