# Vercel deployment notes

The pipeline is **local/offline first**. Vercel runs a thin FastAPI API over
precomputed artifacts; it does not run clustering or the CSV ingest at request
time.

## What is deployed

- `app.py` — FastAPI entrypoint (Vercel detects it from `requirements.txt`)
- `config.yaml` — read-only config
- `src/` — path resolution, preview rendering, validation, approval gateway,
  draft-only adapters and commit orchestrator
- `artifacts/runs/<run_id>/` — precomputed, immutable run evidence

`requirements.txt` contains only runtime dependencies. Heavy local pipeline
packages live in `requirements-dev.txt`.

## Local development

```powershell
pip install -r requirements-dev.txt
uvicorn app:app --reload
python -m unittest discover -s tests -v
```

Useful endpoints:

- `GET /api/health`
- `GET /api/runs`
- `GET /api/runs/{run_id}/preview` — exact Phase 5 payload
- `GET /api/runs/{run_id}/preview.md` — human-readable rendering
- `GET /api/runs/{run_id}` — validation + manifest summary
- `GET /api/runs/{run_id}/audit` — ephemeral audit events
- `POST /api/runs/{run_id}/approval` — `{ "approver": "...", "reject": false, "reason": "" }`
- `POST /api/runs/{run_id}/commit` — `{ "token": { ...approval token... } }`

## Regenerating a precomputed run

Run phases locally, then commit the resulting `artifacts/runs/<run_id>/`
directory:

```powershell
python -m src.phase2 --csv groww_reviews.csv --config config.yaml
python -m src.phase3 --run-id <run_id> --run-date YYYY-MM-DD
python -m src.phase4 --run-id <run_id>
python -m src.phase5 --run-id <run_id>
```

## Filesystem behavior

| Concern | Local | Vercel |
|---|---|---|
| Read config/prompts/artifacts | project root | bundled project root |
| Write artifacts/cache | project root | `/tmp/groww_reviews` |
| Audit trail | `store/audit.jsonl` | `/tmp/groww_reviews/store/audit.jsonl` |
| Approval token | run directory | `/tmp/groww_reviews/artifacts/runs/<run_id>/` |
| Notes records | `store/notes.jsonl` | `/tmp/groww_reviews/store/notes.jsonl` |
| Email drafts | `store/drafts.jsonl` | `/tmp/groww_reviews/store/drafts.jsonl` |
| Durable across invocations | yes | **no** |

`GROWW_RUNTIME_DIR` overrides the ephemeral root. On Vercel, `VERCEL` /
`VERCEL_ENV` is set automatically; the code then redirects every project-relative
write to `/tmp` so the read-only deployment filesystem is never touched.

> The audit trail, token, notes and drafts are intentionally ephemeral in this
> prototype. Production use needs a durable backend (Blob/KV/Postgres). Stale
> `approval_token.json` files are excluded from the deployment bundle.

## Phase 7 status

Phase 7 is implemented: the commit endpoint validates the exact preview
payload, authorizes only `notes.append_entry` and `email.create_draft`, and
writes one append-only note plus one draft record. No transmit capability
exists.

Confirm these before production use:
- Ephemeral writes are acceptable: `notes.jsonl`, `drafts.jsonl` and the audit
  trail disappear after a cold start.
- The approval token is returned to the caller and posted back to the commit
  endpoint; the gateway state is rebuilt from the audit event for that token.
- Single-use enforcement is per warm instance. For replay protection across
  Vercel invocations, persist consumed `token_id`s (or sign tokens).
- `preview.json` is the commit source for version 1; `preview.vN.json` is
  supported for future edited versions. Both are checked against the token.

## Deploy

```powershell
vercel --prod
```

`vercel.json` sets a 60-second function duration and excludes tests, local
`store/`, caches, scratch runs, and the raw CSV from the function bundle.
