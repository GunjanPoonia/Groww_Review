# Groww Review Insights — Weekly Product Pulse

This prototype turns public Groww app reviews into a validated weekly product pulse and a reusable fee-clarification draft. It is **offline/deterministic by default** (`LLM_MODE=local`) and uses a **human approval gate** before any write-capable action.

## Deliverables (real run)

Generated from real run `run_20261221_175315_ee64` (`artifacts/runs/run_20261221_175315_ee64/`):

- `deliverables/weekly_pulse.md` — copied from the run’s `pulse.md` (not hand-regenerated).
- `deliverables/notes_doc_snippet.md` — fenced JSON record from a real approved commit (Phase 7/8 path).
- `deliverables/email_draft.txt` — draft email from the same approved commit (`status: draft`, no send).
- `deliverables/source_list.md` — official allowlisted sources + link-check record.
- `deliverables/demo_script.md` — ≤3-minute demo script including reject + approve.

Source data: `groww_reviews.csv` (10,606 rows; 2025-06-02 → 2026-03-17). The selected 12-week reproducible window for this run is 2026-09-27 → 2026-12-20 (observed 2026-09-28 → 2026-12-20; 10,606 in window, 3,090 substantive, 7,516 noise).

## How to run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

Generate the preview (Phase A, no store writes):

```powershell
python -m src.pipeline --config config.yaml --csv groww_reviews.csv
```

This prints a run id and writes immutable artifacts under `artifacts/runs/<run-id>/`:
`insights.json`, `pulse.md`, `explainer.md`, `link_checks.json`, `outputs.json`, `manifest.json`, `validation_result.json`, and on pass `preview.json` / `preview.v1.json`.

Run the approval CLI (Phase B):

```powershell
python -m src.ui.cli --run-id <printed-run-id> --config config.yaml --csv groww_reviews.csv
```

Non-interactive (for automation/demo only):

```powershell
python -m src.ui.cli --run-id <run-id> --approve --approver "name@example.com"
python -m src.ui.cli --run-id <run-id> --reject  --approver "name@example.com" --reason "reason"
```

Tests / CI safety gates:

```powershell
python -m pytest -q
```

## Where MCP approval happens

- The pipeline generates artifacts and writes `preview.json` / `preview.v1.json` **only after validation passes**. It does **not** write to `store/notes.jsonl` or `store/drafts.jsonl`.
- Approval happens in `src/ui/cli.py` after the preview is shown. The operator must choose **Approve / Reject / Edit then approve / Quit** (default is blocked).
- On **Approve**, `Gateway.request_approval(...)` issues a scoped, time-limited, single-use token (run + artifact-version bound, TTL from config). The token is authorized for only:
  - `notes.append_entry` (append-only)
  - `email.create_draft` (draft-only)
- `src/orchestrator.commit(...)` authorizes the token for both capabilities before any adapter runs and commits only the exact preview payload. **No token => no tool call.**
- On **Reject**, an audit event is recorded and **no token is issued**; notes/drafts stores are not written.
- On **Edit then approve**, edited text is revalidated and saved as `preview.vN.json` (new artifact version) before a new approval decision.
- Structural safety: `email.send` / submit is absent from the capability registry (`src/adapters/base.py`); CI gates enforce this (`tests/test_no_send_capability.py`, `tests/test_gateway.py`).

## What fee issue was identified from reviews

- **Detected fee issue key:** `brokerage` (status: detected).
- **Evidence count:** 155 review-backed matches in the run window (min threshold 10).
- **Example quote IDs (evidence-backed):** `as_14927289618`, `gp_5e448fc9-c4fb-425f-9117-3016773c5dcb`, `gp_75bd36bb-49ee-4418-b839-2c71e27d8876`, `gp_8d745daa-0e18-4540-9267-d5992934a42a`, `gp_e9d878f1-cbfc-4218-b4ad-96b48450de44`.
- **Misunderstanding:** “Users read 'no AMC / no hidden charges' as 'no brokerage', then see a per-order brokerage on both buy and sell (especially intraday).”
- **Dataset context:** the assignment dataset note cites 362 fee mentions / 172 brokerage mentions overall. An independent keyword scan over the full CSV found 299 fee-keyword rows and 172 brokerage/broker rows; the selected fee issue uses 155 evidence-backed brokerage reviews in the reproducible 12-week window.

## Vercel deployment (precomputed API)

The project is Vercel-friendly for the selected shape: **FastAPI over precomputed run artifacts** (no request-time clustering/CSV ingest).

- `app.py` exposes `/api/health`, `/api/runs`, `/api/runs/{run_id}/preview(.md)`, `/api/runs/{run_id}/approval`, `/api/runs/{run_id}/commit`.
- Bundled artifacts/config are read from the deployment; runtime writes (audit/token/notes/drafts) go to `/tmp` on Vercel (`src/paths.py`).
- Runtime deps are slim (`requirements.txt`); heavy local ML/test deps are in `requirements-dev.txt`.
- **Caveat:** `/tmp` is ephemeral and token replay protection is only per-instance. For production, persist audit/notes/drafts/consumed token IDs (DB/KV/Blob).

See `VERCEL.md` for details.
