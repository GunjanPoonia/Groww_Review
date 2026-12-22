# Architecture Document
## Groww Review → Insight → Communication Workflow

| Field | Value |
|---|---|
| Document | architecture.md |
| Version | 1.0 |
| Date | 2026-12-21 |
| Status | Draft for implementation |
| Derived from | `PRD.md` v1.0 (source: `ProblemStatement.txt`) |
| Scope | Logical + physical architecture of the prototype and its extension path |

---

## 1. Architectural Purpose

This document describes how the system realizes the PRD. The central architectural constraint is a **hard separation between a read-only generation phase and a write-capable commit phase**, with a single approval choke point between them.

The PRD's goals translate into the following architectural obligations:

| PRD goal | Architectural obligation |
|---|---|
| G1–G3 (insights) | A deterministic review-intelligence pipeline with retrieval-based quote extraction and evidence-gated fee detection |
| G4–G5 (outputs) | Two independent generators plus a validator chain that enforces every numeric limit before preview |
| G6 (approval-gated MCP) | A fail-closed gatekeeper that is the **only** path to any write-capable tool |
| G7 (traceability) | Immutable run artifacts keyed by `run_id`; every claim resolves to a `review_id` or a verified URL |

---

## 2. Architecture Principles

1. **Generate ≠ Commit.** Generation never touches an external system. Only the orchestrator, holding a valid approval token, may invoke write tools.
2. **Fail closed.** Missing, expired, or mismatched approval ⇒ no tool call. Default state is blocked (FR-4.2, FR-4.3).
3. **Quotes are retrieved, not generated.** The LLM chooses `review_id`s; the system copies `review_text` verbatim from the parsed row (FR-1.6, NFR-3).
4. **Capabilities are structural.** The email adapter exposes `create_draft` only; **no send capability is registered at all** (FR-4.6). The notes adapter exposes `append` only; no overwrite/delete exists.
5. **Evidence before narrative.** Fee issue detection runs on matched review evidence, and requires resolvable `example_quote_ids` before the explainer generator may run (FR-1.7, FR-1.8).
6. **Links come from an allowlist.** URLs are injected from verified config; generators cannot emit arbitrary URLs (FR-3.4, FR-3.6).
7. **Everything is auditable.** Append-only stores and an append-only audit log; edits create new versions, never mutations (NFR-2, NFR-4).
8. **Prototype-simple, production-shaped.** Simulated adapters are used now, but the tool contracts are real MCP-style JSON schemas so real servers can be swapped in later (§11).

---

## 3. Context View (System Boundary)

```mermaid
flowchart LR
    ANALYST[Analyst / Reviewer] -->|runs pipeline| SYSTEM
    APPROVER[Approver: PM or Support Lead] -->|Approve / Reject / Edit| GATE{{Approval Gate}}
    CSV[(groww_reviews.csv<br/>public reviews)] --> SYSTEM
    CONFIG[(config.yaml<br/>limits, seed, source allowlist)] --> SYSTEM
    SYSTEM -->|preview of pulse + explainer| APPROVER
    SYSTEM -->|read-only enrichment| LLM[LLM / embedding provider]
    SYSTEM -->|link verification| WEB[Official sites<br/>Groww / SEBI / NSE / BSE]
    GATE -->|approved commit| SYSTEM
    SYSTEM -->|append structured record| DOC[(Notes / Doc store)]
    SYSTEM -->|create draft only| MAIL[(Email drafts store)]
    SYSTEM -->|every gate event| AUDIT[(Audit log)]
    DOC -->|snippet| PM[Product team]
    MAIL -->|draft for human review| SUPPORT[Support team]
```

**External actors:** Analyst, Approver, Product team (consumer of pulse), Support team (consumer of snippet).
**External systems:** LLM provider, public review CSV, official source websites.
**Write sinks:** Notes/Doc store, Email drafts store, Audit log — all reached only through the gate.

---

## 4. Logical Component View

```mermaid
flowchart TB
    subgraph PHASE_A["PHASE A — GENERATION (read-only)"]
        A1[1. Ingestion & Schema Validation]
        A2[2. Normalization & Windowing]
        A3[3. Theme Clustering Engine]
        A4[4. Theme Ranker & Quote Selector]
        A5[5. Fee Confusion Detector]
        A6[6a. Weekly Pulse Generator]
        A7[6b. Fee Explainer Generator]
        A8[7. Validation / Guardrail Chain]
        A9[(Run Artifact Store<br/>insights.json, pulse.md,<br/>explainer.md, preview.json, manifest.json)]
        A1 --> A2 --> A3 --> A4 --> A5
        A4 --> A6
        A5 --> A7
        A6 --> A8
        A7 --> A8
        A8 --> A9
    end

    subgraph PHASE_B["PHASE B — COMMIT (write-capable)"]
        B1[8. Preview / Review UI]
        B2[9. Approval Gateway<br/>fail-closed state machine]
        B3[10. Commit Orchestrator]
        B4[11a. MCP Adapter: Notes/Doc]
        B5[11b. MCP Adapter: Email Draft]
        B6[(12a. Doc store<br/>append-only JSONL)]
        B7[(12b. Draft store<br/>append-only JSONL)]
        B8[(12c. Audit log<br/>append-only JSONL)]
        B1 --> B2 --> B3
        B3 --> B4 --> B6
        B3 --> B5 --> B7
        B2 --> B8
        B3 --> B8
    end

    A9 --> B1
    B1 -.->|Reject: no writes| A9
```

### 4.1 Component responsibilities

| # | Component | Responsibility | PRD mapping |
|---|---|---|---|
| 1 | Ingestion & Schema Validation | Parse CSV, verify all six columns, dedupe on `review_id`, drop empty text, fail loudly on drift | FR-1.1 |
| 2 | Normalization & Windowing | Apply 8–12 week rolling window, build `normalized_text` (lowercase, emoji/URL stripped) **alongside** raw text; bucket noise | FR-1.2, §4.3 |
| 3 | Theme Clustering Engine | Embed/LLM-cluster substantive reviews; merge/split to ≤5; assign one theme or `other/noise`; compute count, share %, avg rating, sentiment, one-line description | FR-1.3, FR-1.4 |
| 4 | Theme Ranker & Quote Selector | Rank top 3 by negative-review count (tie: volume); select 3 quote **IDs** from real rows, preferring top themes + fee issue; fetch raw text by ID | FR-1.5, FR-1.6 |
| 5 | Fee Confusion Detector | Keyword candidate scan → LLM classification → threshold → one `identified_fee_issue` with `evidence_count` + resolvable `example_quote_ids`; else `none_detected` | FR-1.7, FR-1.8, FR-1.9 |
| 6a | Weekly Pulse Generator | Render the four labeled sections; ≤250 words; include the date window | FR-2.1–FR-2.7 |
| 6b | Fee Explainer Generator | Render ≤6 neutral bullets + exactly 2 allowlisted links + `Last checked:`; skip if no fee issue | FR-3.1–FR-3.7 |
| 7 | Validation / Guardrail Chain | Enforce theme count, word count, quote count/fidelity, bullet count, link count, schema, tone heuristic; block preview on failure | NFR-1–NFR-3, NFR-7 |
| 8 | Preview / Review UI | Show pulse, explainer, exact payloads; Approve / Reject / Edit; default blocked | FR-4.1, FR-4.2 |
| 9 | Approval Gateway | State machine + scoped, single-use token carrying approver identity + timestamp | FR-4.2, FR-4.3, FR-4.7 |
| 10 | Commit Orchestrator | Validate token, build payloads from the **approved version**, call both adapters, collect results, write audit | FR-4.4, FR-4.5, FR-4.7 |
| 11a | Notes/Doc MCP Adapter | `append_entry` only; writes the exact six-field record | FR-4.4 |
| 11b | Email MCP Adapter | `create_draft` only; subject + body; **no send tool exists** | FR-4.5, FR-4.6 |
| 12 | Stores | Append-only JSONL for notes, drafts, audit; immutable run artifacts on disk | NFR-4, NFR-9 |

---

## 5. Data Flow

### 5.1 Generation flow (read-only)

```mermaid
sequenceDiagram
    participant U as Analyst
    participant IN as Ingest+Normalize
    participant IE as Intelligence Engine
    participant G as Generators
    participant V as Validator Chain
    participant S as Run Artifact Store
    participant L as LLM / Web

    U->>IN: run(config, csv_path)
    IN->>IN: validate schema, dedupe, window, noise-bucket
    IN->>IE: rows[raw_text, normalized_text, review_id...]
    IE->>L: embeddings / cluster labels (≤5)
    L-->>IE: theme assignments
    IE->>IE: rank top 3, pick 3 quote IDs
    IE->>L: classify fee-candidate reviews
    L-->>IE: fee issue + evidence IDs
    IE->>IE: verify evidence IDs resolve to rows
    IE->>S: insights.json (FR-1.9)
    IE->>G: insights + verified link allowlist
    G->>L: draft pulse / explainer (temp≈0)
    L-->>G: text
    G->>V: artifacts + limits
    V->>V: count/fidelity/schema/URL/tone checks
    alt checks pass
        V->>S: pulse.md, explainer.md, preview.json, manifest.json
        S-->>U: AWAITING_APPROVAL + preview
    else check fails
        V-->>U: VALIDATION_FAILED (no preview, no writes)
    end
```

### 5.2 Commit flow — approved

```mermaid
sequenceDiagram
    participant A as Approver
    participant UI as Preview UI
    participant GW as Approval Gateway
    participant OR as Commit Orchestrator
    participant ND as Notes MCP Adapter
    participant EM as Email MCP Adapter
    participant AU as Audit Log

    A->>UI: Approve (identity, optional edits)
    UI->>GW: request_approval(run_id, version, approver)
    GW->>GW: validate state = AWAITING_APPROVAL
    GW->>AU: log(approval_granted, approver, ts)
    GW-->>OR: single-use scoped token(run_id, version)
    par doc write
        OR->>ND: append_entry(payload)
        ND-->>OR: entry_id
    and email draft
        OR->>EM: create_draft(subject, body)
        EM-->>OR: draft_id (status=draft)
    end
    OR->>AU: log(tool_called, results, ts)
    OR-->>UI: DONE (doc entry_id + draft_id)
```

### 5.3 Commit flow — rejected (zero writes)

```mermaid
sequenceDiagram
    participant A as Approver
    participant UI as Preview UI
    participant GW as Approval Gateway
    participant AU as Audit Log

    A->>UI: Reject (reason)
    UI->>GW: reject(run_id, approver, reason)
    GW->>AU: log(approval_rejected, approver, ts, reason)
    GW-->>UI: REJECTED → AWAITING_APPROVAL
    Note over UI,AU: No token issued ⇒ both MCP adapters unreachable.<br/>Doc store, draft store unchanged (FR-4.8).
```

---

## 6. Approval Gateway (Core Safety Component)

### 6.1 State machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> INGESTING: run()
    INGESTING --> INSIGHTS_READY: insights persisted
    INSIGHTS_READY --> GENERATING: generators invoked
    GENERATING --> VALIDATING: artifacts produced
    VALIDATING --> AWAITING_APPROVAL: all checks pass
    VALIDATING --> FAILED: check fails
    AWAITING_APPROVAL --> AWAITING_APPROVAL: Edit then approve (new version)
    AWAITING_APPROVAL --> COMMITTING: Approve + valid token
    AWAITING_APPROVAL --> AWAITING_APPROVAL: Reject (logged, no writes)
    COMMITTING --> DONE: both adapters succeeded
    COMMITTING --> PARTIAL_FAILURE: one adapter failed
    PARTIAL_FAILURE --> COMMITTING: retry with same token scope
    DONE --> [*]
    FAILED --> [*]
```

### 6.2 Token contract

```json
{
  "token_id": "appr_<uuid>",
  "run_id": "run_20261221_001",
  "artifact_version": 2,
  "approver": "support.lead@example.internal",
  "approved_at": "2026-12-21T10:32:11Z",
  "scope": ["notes.append_entry", "email.create_draft"],
  "single_use": true,
  "expires_at": "2026-12-21T10:37:11Z"
}
```

Rules enforced by the gateway before any tool call:

- State must be `AWAITING_APPROVAL` and token must be unused + unexpired.
- `token.run_id` and `token.artifact_version` must match the payload being committed (prevents committing stale/edited-out content).
- Requested capability must appear in `token.scope`.
- Every decision (including rejection) is appended to the audit log with approver + timestamp (FR-4.7).

### 6.3 Capability registry (structural enforcement of "no auto-send")

```json
{
  "tools": [
    {
      "name": "notes.append_entry",
      "description": "Append a weekly pulse record to the notes document",
      "mode": "append_only",
      "supports": ["read_back"],
      "forbidden": ["overwrite", "delete"]
    },
    {
      "name": "email.create_draft",
      "description": "Create an email draft for human review",
      "mode": "draft_only",
      "supports": ["read_back"],
      "forbidden": ["send", "submit", "schedule_send"]
    }
  ]
}
```

> There is deliberately **no** `email.send` entry. A caller cannot send even if it tries, because the capability does not exist in the registry. This is stronger than a policy check (FR-4.6).

---

## 7. Interface Contracts

### 7.1 Internal module APIs

| Module | Function | Input | Output |
|---|---|---|---|
| `ingest.py` | `load_and_validate(path, schema)` | CSV path | `list[Review]` or `SchemaError` |
| `normalize.py` | `window_and_normalize(reviews, weeks, today)` | reviews, config | cleaned rows with `normalized_text`, `is_noise` |
| `clustering.py` | `cluster(rows, max_themes, seed)` | normalized rows | `list[Theme]` with counts, share, rating, sentiment |
| `ranking.py` | `top_themes(themes, n=3)` | themes | ranked top 3 |
| `quotes.py` | `select_quotes(rows, themes, n=3)` | rows + themes | 3 quote records with raw text + `source_url` |
| `fee_detector.py` | `detect_fee_issue(rows, min_evidence)` | rows | `FeeIssue` or `none_detected` |
| `pulse.py` | `generate_pulse(insights, window, version)` | insights | Markdown string |
| `explainer.py` | `generate_explainer(fee_issue, verified_links, run_date)` | fee issue + links | Markdown string or `needs_source_verification` |
| `validators.py` | `validate_all(artifacts, config)` | artifacts | `ValidationReport` (pass/fail + reasons) |
| `gateway.py` | `request_approval(...) / reject(...)` | run + approver | token or rejection event |
| `orchestrator.py` | `commit(run_id, token)` | approved token | `{entry_id, draft_id}` |
| `adapters/notes.py` | `append_entry(payload)` | six-field record | `entry_id` |
| `adapters/email.py` | `create_draft(subject, body)` | draft content | `draft_id`, `status="draft"` |

### 7.2 MCP tool schemas

**`notes.append_entry`**

```json
{
  "type": "object",
  "properties": {
    "date": { "type": "string", "format": "date" },
    "top_themes": {
      "type": "array", "minItems": 3, "maxItems": 3,
      "items": {
        "type": "object",
        "properties": {
          "theme": { "type": "string" },
          "review_count": { "type": "integer" },
          "share_pct": { "type": "number" },
          "sentiment": { "enum": ["positive", "negative", "mixed"] }
        },
        "required": ["theme", "review_count", "share_pct", "sentiment"]
      }
    },
    "weekly_pulse": { "type": "string", "maxLength": 2000 },
    "identified_fee_issue": { "type": "string" },
    "explanation_bullets": { "type": "array", "minItems": 1, "maxItems": 6 },
    "source_links": { "type": "array", "minItems": 2, "maxItems": 2, "items": { "type": "string", "format": "uri" } }
  },
  "required": ["date", "top_themes", "weekly_pulse", "identified_fee_issue", "explanation_bullets", "source_links"],
  "additionalProperties": false
}
```

**`email.create_draft`**

```json
{
  "type": "object",
  "properties": {
    "subject": { "type": "string", "const": "Weekly Product Pulse + Customer Clarification — <date>" },
    "body": { "type": "string" },
    "auto_send": { "type": "boolean", "const": false, "default": false }
  },
  "required": ["subject", "body"],
  "additionalProperties": false
}
```

### 7.3 Core domain types

```ts
type Review = {
  review_id: string; source: "Google Play" | "Apple App Store";
  date: string; rating: 1|2|3|4|5;
  review_text: string; source_url: string;
  normalized_text?: string; is_noise?: boolean; theme_id?: string;
};

type Theme = {
  theme_id: string; theme_name: string; review_count: number;
  share_pct: number; avg_rating: number;
  sentiment: "positive"|"negative"|"mixed"; description: string;
};

type Quote = {
  review_id: string; source: string; date: string; rating: number;
  text: string; source_url: string; theme: string;
};

type FeeIssue = {
  name: string; misunderstanding: string; evidence_count: number;
  example_quote_ids: string[]; status: "detected"|"none_detected";
};

type RunManifest = {
  run_id: string; window_start: string; window_end: string;
  total_reviews: number; seed: number; model: string;
  prompt_versions: Record<string,string>; config_hash: string; created_at: string;
};
```

---

## 8. Physical / Storage View

```text
groww_reviews/                       # repository root
├── PRD.md
├── architecture.md
├── README.md                         # deliverable (run / approval / fee issue)
├── groww_reviews.csv                 # input
├── config.yaml                       # limits, seed, window, source allowlist
├── src/
│   ├── pipeline.py                   # orchestrates Phase A
│   ├── ingest.py  normalize.py
│   ├── clustering.py  ranking.py  quotes.py  fee_detector.py
│   ├── pulse.py  explainer.py  validators.py
│   ├── gateway.py  orchestrator.py
│   ├── adapters/
│   │   ├── base.py                   # ToolRegistry / capability checks
│   │   ├── notes.py                  # append-only doc store
│   │   ├── email.py                  # draft-only store
│   │   └── audit.py                  # append-only audit log
│   └── ui/
│       ├── cli.py                    # prompt-based approval (demo default)
│       └── preview.py                # renders pulse + explainer + payloads
├── artifacts/runs/<run_id>/
│   ├── insights.json                 # FR-1.9 audit record
│   ├── pulse.md
│   ├── explainer.md
│   ├── preview.json                  # exact payloads shown to approver
│   └── manifest.json                 # seed, model, prompt versions, config hash
├── store/
│   ├── notes.jsonl                   # appended doc records
│   ├── drafts.jsonl                  # created drafts (status=draft)
│   └── audit.jsonl                   # gate events + tool calls
├── deliverables/
│   ├── weekly_pulse.md
│   ├── notes_doc_snippet.md
│   └── email_draft.txt
└── tests/
    ├── test_validators.py
    ├── test_gateway.py
    └── test_no_send_capability.py
```

All stores are append-only JSONL so a run can be replayed/audited. The prototype uses local files; a real Notion/Gmail deployment swaps only the adapter implementations (§11).

---

## 9. Configuration Contract

```yaml
window_weeks: 12              # allowed 8–12
max_themes: 5
top_n: 3
quote_count: 3
min_fee_evidence: 10          # PRD §13 open question Q4 (proposed)
max_pulse_words: 250
max_explainer_bullets: 6
source_links_count: 2
seed: 42
llm:
  model: "<configured model>"
  temperature: 0.0
  prompt_versions:
    clustering: "v1"
    pulse: "v1"
    explainer: "v1"
    fee_classify: "v1"
official_sources:             # allowlist; verified at runtime
  - https://groww.in/pricing
  - https://groww.in/help
  - https://www.sebi.gov.in/
  - https://www.nseindia.com/
  - https://www.bseindia.com/
approval:
  token_ttl_seconds: 300
  require_identity: true
```

Every run writes a hash of this config into `manifest.json` (NFR-5 reproducibility).

---

## 10. Validation / Guardrail Chain

Executed in order between generation and preview. Any failure ⇒ `VALIDATION_FAILED`, no preview, no writes.

| Validator | Check | PRD rule |
|---|---|---|
| `SchemaValidator` | six-field doc payload has exact keys, no extras | FR-4.4 |
| `ThemeCountValidator` | `len(themes) <= 5`, `len(top_3) == 3` | FR-1.3, FR-1.5 |
| `WordCountValidator` | pulse body ≤250 words (headings/labels excluded) | FR-2.1 |
| `QuoteFidelityValidator` | each quote `text == review_text[review_id]` byte-for-byte; URL present | FR-1.6, NFR-3 |
| `BulletCountValidator` | `1 <= bullets <= 6` | FR-3.2 |
| `SourceValidator` | exactly 2 URLs, both in verified allowlist, both reachable | FR-3.4, FR-3.6 |
| `LastCheckedValidator` | literal `Last checked: YYYY-MM-DD` present | FR-3.5 |
| `FeeDerivationValidator` | `example_quote_ids` non-empty and resolvable; issue not from config example | FR-1.8 |
| `ToneValidator` | heuristic scan for marketing/blame/speculation words in explainer | FR-3.3, NFR-7 |
| `DraftSafetyValidator` | subject prefix correct; `auto_send == false`; no send capability referenced | FR-4.5, FR-4.6 |

---

## 11. Decision Log (ADRs)

| ADR | Decision | Rationale | Status |
|---|---|---|---|
| ADR-01 | Two-phase generate/commit with fail-closed gate | Prevents any accidental external write; directly satisfies FR-4.2/4.3 | Accepted |
| ADR-02 | Simulated MCP adapters with real JSON schemas | Problem statement explicitly allows simulated approval; keeps swap path to real servers | Accepted |
| ADR-03 | Quote text copied by `review_id`, not generated | Only reliable way to guarantee verbatim fidelity (NFR-3) | Accepted |
| ADR-04 | Fee detection is evidence-first with resolvable quote IDs | Prevents invented fee scenarios (FR-1.8, PRD risk #1) | Accepted |
| ADR-05 | Source URLs injected from verified allowlist | Structurally prevents fabricated links (FR-3.6) | Accepted |
| ADR-06 | No `email.send` tool in registry at all | Stronger than runtime policy; makes auto-send impossible (FR-4.6) | Accepted |
| ADR-07 | Append-only JSONL everywhere; edits = new versions | Auditability + safe re-approval after edits (NFR-4) | Accepted |
| ADR-08 | Clustering via embeddings + LLM labeling, merged to ≤5 | Scales to 10k rows; deterministic with fixed seed | Proposed |
| ADR-09 | CLI approval for demo; optional web preview later | Minimum bar is a visible approval step; CLI is fastest to demo | Accepted |
| ADR-10 | 12-week default window with last-7-days note in pulse | PRD §13 Q1 proposed default | Proposed |

---

## 12. Cross-Cutting Concerns

### 12.1 Security & privacy
- No PII enrichment; review text quoted minimally and only with `source_url`.
- Approver identity recorded from the CLI/config, not inferred from review data.
- Config holds no secrets in v1; if a real LLM provider is used, credentials come from environment variables, never from `config.yaml` or artifacts.

### 12.2 Determinism & reproducibility
- Fixed seed, temperature ≈0, recorded model name + prompt versions + config hash in `manifest.json` (NFR-5).
- Same CSV + config + seed ⇒ same themes, ranking, and quotes; LLM phrasing may vary slightly, so snapshot tests assert structure and limits, not exact prose.

### 12.3 Error handling
| Failure | Behavior |
|---|---|
| Schema drift | Abort Phase A with explicit missing/extra column list |
| Fewer than 3 substantive reviews | Abort; do not fabricate quotes |
| No fee issue above threshold | `none_detected`; skip explainer; preview shows only pulse with visible reason |
| Official link unreachable | Mark explainer `needs_source_verification`; approval gate stays enabled |
| Validator failure | `VALIDATION_FAILED`; no preview payloads written |
| One adapter fails during commit | `PARTIAL_FAILURE`; retry with same scoped token; audit both attempts |
| Invalid/expired/stale token | Reject call before adapter invocation; log `tool_blocked` |

### 12.4 Observability
- `audit.jsonl` events: `run_started`, `insights_persisted`, `validation_passed/failed`, `approval_requested`, `approval_granted/rejected`, `tool_called`, `tool_blocked`, `commit_done`.
- Each event carries `run_id`, `artifact_version`, actor, timestamp, and result.

---

## 13. Testing Strategy

| Level | Tests |
|---|---|
| Unit | `load_and_validate` on malformed CSV; window boundaries; noise bucketing; theme merge to ≤5; top-3 tie-break; fee threshold; each validator |
| Safety | Reject path makes **zero** writes; invalid token blocks both adapters; `ToolRegistry` contains no send/overwrite/delete capability; `auto_send` forced false |
| Integration | Full run over `groww_reviews.csv` → preview → approve → doc record + draft created; verify six exact keys and subject line |
| Fidelity | Every quote equals its source row byte-for-byte; every `source_url` resolves to the row's URL |
| Reproducibility | Two runs with same seed/config produce identical `insights.json` (snapshot) |
| Limits | Word count ≤250, bullets ≤6, themes ≤5, quotes = 3, links = 2 |

Safety tests are gating: CI must fail if a send/overwrite capability is ever registered.

---

## 14. Deployment View

**Prototype (v1):** single local process, CLI UI, local JSONL stores, LLM called over HTTPS. Suitable for the ≤3-minute demo and local README instructions.

**Optional extension (not in scope):** hosted scheduler triggers the pipeline weekly; web preview UI replaces CLI; Notes adapter targets Notion API via MCP; Email adapter targets Gmail drafts API via MCP — same tool schemas, same gateway, no change to the generation phase.

---

## 15. Architecture ↔ Requirements Traceability

| PRD requirement | Architectural element |
|---|---|
| FR-1.1 | Component 1 / `ingest.py` |
| FR-1.2 | Component 2 / `normalize.py` / `config.yaml.window_weeks` |
| FR-1.3, FR-1.4 | Component 3 / `clustering.py` + `ThemeCountValidator` |
| FR-1.5, FR-1.6 | Component 4 / `ranking.py`, `quotes.py` + `QuoteFidelityValidator` |
| FR-1.7, FR-1.8, FR-1.9 | Component 5 / `fee_detector.py` + `FeeDerivationValidator` + `insights.json` |
| FR-2.1–FR-2.7 | Component 6a / `pulse.py` + `WordCountValidator` + `manifest.json` |
| FR-3.1–FR-3.7 | Component 6b / `explainer.py` + `SourceValidator`, `LastCheckedValidator`, `ToneValidator` |
| FR-4.1, FR-4.2 | Component 8 / `ui/preview.py`, `ui/cli.py` |
| FR-4.3, FR-4.7 | Component 9 / `gateway.py` + `audit.jsonl` |
| FR-4.4 | Component 11a / `notes.append_entry` + exact-key `SchemaValidator` |
| FR-4.5, FR-4.6 | Component 11b / `email.create_draft` + ADR-06 capability registry |
| FR-4.8 | Gateway reject path (§5.3) — no token ⇒ no writes |
| NFR-1 | Validator chain (§10) |
| NFR-2, NFR-4 | Append-only stores + audit events + run artifacts |
| NFR-5 | `manifest.json` (seed, model, prompt versions, config hash) |
| NFR-6 | Batch clustering over 10k rows in one run |
| NFR-9 | Markdown + JSON/JSONL artifacts only |

---

## 16. Open Questions Carried from PRD

1. Default window 12 weeks vs 8 weeks — ADR-10 proposes 12 with a last-7-days note (PRD §13 Q1).
2. `top_themes` payload shape — this architecture uses full objects per PRD §7.1 (PRD §13 Q2).
3. Real vs simulated integrations — simulated now, adapters ready (ADR-02; PRD §13 Q3).
4. Minimum fee evidence threshold — `min_fee_evidence: 10` in config, tune after first run (PRD §13 Q4).

---

## 17. Definition of Done (Architecture View)

The architecture is realized when: Phase A produces validated, traceable artifacts in `artifacts/runs/<run_id>/`; the preview shows both outputs plus exact payloads; the gateway refuses all writes until an explicit scoped approval; and on approval exactly two capabilities execute — `notes.append_entry` and `email.create_draft` — with `email.send` absent from the registry, every event recorded in `audit.jsonl`, and the reject path provably making zero writes.
