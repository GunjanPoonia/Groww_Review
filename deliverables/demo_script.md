# Demo Script (≤ 3 minutes)

This demo uses the real precomputed run `run_20261221_175315_ee64` and the Phase 8 CLI. It shows both the **reject** and **approve** paths.

## Prep (before recording)

```powershell
cd C:\Users\ishwa\OneDrive\Desktop\Groww_Reviews
.\.venv\Scripts\Activate.ps1   # optional
```

Optional clean demo workspace (keeps repo `store/` untouched):

```powershell
$env:GROWW_RUNTIME_DIR="$env:TEMP\groww_demo"
```

## Timed walkthrough

| Time | Action | What to show |
|---|---|---|
| 0:00–0:25 | Show input + goal | Open `groww_reviews.csv` header/row count and state goal: weekly pulse + fee explainer, no auto-send. Mention window is reproducible (12 weeks, anchor = max date). |
| 0:25–0:55 | Generate preview | Run `python -m src.pipeline --config config.yaml --csv groww_reviews.csv --today 2026-12-21`. Point to printed run id, PASS validation, and `artifacts/runs/<run-id>/insights.json` (<=5 themes, top 3, 3 verbatim quotes, brokerage fee issue). |
| 0:55–1:30 | Show outputs | Open `artifacts/runs/run_20261221_175315_ee64/pulse.md` and `explainer.md`/preview: <=250 words, 4 sections, 3 quotes with source/date/id, 6 bullets, 2 official links, `Last checked:` line, `auto_send: false`. |
| 1:30–1:55 | **Reject path (no writes)** | Run `python -m src.ui.cli --run-id run_20261221_175315_ee64 --config config.yaml --csv groww_reviews.csv`. Choose `Reject`, enter reason + identity. Show “Rejected — no writes occurred.” Then show `store/notes.jsonl` and `store/drafts.jsonl` do not exist / unchanged and audit records `approval_rejected`. |
| 1:55–2:30 | **Approve path (gated commit)** | Run the same CLI and choose `Approve`, enter approver identity. Show JSON result with `doc_...` and `dr_...`. Show draft status is `draft` and only `notes.append_entry` + `email.create_draft` were called (audit `tool_called`/`commit_done`). |
| 2:30–3:00 | Show deliverables | Open `deliverables/weekly_pulse.md`, `deliverables/notes_doc_snippet.md`, `deliverables/email_draft.txt`, `deliverables/source_list.md`, and `README.md` (How to run / Where MCP approval happens / Fee issue). |

## Commands used in demo

```powershell
# Generate (preview only)
python -m src.pipeline --config config.yaml --csv groww_reviews.csv --today 2026-12-21

# Interactive approve/reject/edit/quit
python -m src.ui.cli --run-id run_20261221_175315_ee64 --config config.yaml --csv groww_reviews.csv

# Evidence
Get-ChildItem store
Get-Content store\audit.jsonl -Tail 10
python -m pytest -q
```

## Safety callouts to make on camera

- No `email.send` capability exists (registry + tests).
- No Notes/Email write happens before explicit approval token.
- Reject path leaves notes/drafts stores unchanged.
- Draft is created with `status: "draft"`; nothing is sent.
