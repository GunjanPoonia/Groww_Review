# Product Requirements Document (PRD)
## Groww Review → Insight → Communication Workflow

| Field | Value |
|---|---|
| Document | PRD.md |
| Version | 1.0 |
| Date | 2026-12-21 |
| Status | Draft for implementation |
| Source | `ProblemStatement.txt` |
| Primary dataset | `groww_reviews.csv` |
| Owner | Product + Support (simulated internal workflow) |

---

## 1. Problem Statement

Groww receives a continuous stream of public app-store reviews. Today, that feedback is not systematically converted into (a) an internal signal that product teams can act on, or (b) a clear, reusable explanation that support teams can use when the same confusion keeps recurring.

This project builds an AI workflow that transforms raw customer feedback into two artifacts:

1. A **structured internal weekly product pulse** (what users are saying, what is trending, what to do).
2. A **standardized, facts-only fee explainer** for the specific charge users are confused about.

Both artifacts are then logged and shared through **MCP-backed actions that require explicit human approval before anything is written or drafted**. No action is automatic.

The goal is to simulate a real Product + Support loop:

- **Product** tracks sentiment and recurring issues week over week.
- **Support** proactively publishes a clear explanation for recurring fee confusion.

---

## 2. Goals and Non-Goals

### 2.1 Goals

| # | Goal |
|---|---|
| G1 | Ingest one public reviews CSV covering the last 8–12 weeks and cluster it into **no more than 5** meaningful themes. |
| G2 | Surface the **top 3 themes** with quantified evidence and **3 real, verbatim user quotes**. |
| G3 | Detect **one recurring fee/charge confusion** directly from the review insights (not a invented scenario). |
| G4 | Generate a **weekly product pulse ≤250 words** with a fixed structure. |
| G5 | Generate a **fee explainer** with **≤6 bullets**, neutral facts-only tone, **2 official source links**, and a `Last checked:` line. |
| G6 | After an **explicit approval gate**, append a structured record to a Notes/Doc and create an **email draft only** (never auto-send). |
| G7 | Make every generated claim traceable back to the source reviews and links. |

### 2.2 Non-Goals

- No automatic sending of email, no posting to public channels, no ticket creation.
- No scraping of new reviews; the workflow consumes the provided CSV (and clearly-labeled sample substitute if needed).
- No pricing changes, no policy decisions, no legal interpretation of charges.
- No user PII enrichment or identity resolution beyond what is already in the public review text.
- No more than 5 themes — deliberately bounded to keep the pulse readable.

---

## 3. Users and Roles

| Role | Needs | Interactions |
|---|---|---|
| Product Manager | Weekly signal on top issues, trends, and action ideas | Reads pulse; approves publishing; uses action ideas for backlog |
| Support Lead | A reusable, verified snippet for recurring fee confusion | Reads fee explainer; approves draft; shares snippet with team |
| Approver (PM or Support Lead) | Control over what leaves the system | Reviews generated outputs → **Approve / Reject / Edit** before any MCP write |
| Analyst / Reviewer (developer) | Reproducible run, auditable outputs | Runs pipeline, inspects CSV, checks traceability |

---

## 4. Input Data

### 4.1 Source

- **File:** `groww_reviews.csv`
- **Coverage:** 2026-09-28 → 2026-12-20 (≈12 weeks, satisfies the 8–12 week requirement)
- **Volume:** 10,606 rows
- **Sources:** Google Play (10,401), Apple App Store (205)
- **Ratings:** 1★ 1,068 · 2★ 151 · 3★ 264 · 4★ 874 · 5★ 8,249

### 4.2 Expected CSV Schema

| Column | Type | Description |
|---|---|---|
| `review_id` | string | Stable unique ID (e.g. `gp_<uuid>` / `as_<id>`) |
| `source` | string | `Google Play` or `Apple App Store` |
| `date` | ISO date | Review date, used for recency windowing |
| `rating` | int 1–5 | Star rating |
| `review_text` | string | Verbatim public review text |
| `source_url` | URL | Direct link back to the public review |

### 4.3 Data Handling Requirements

- Accept only rows with a valid `date` inside the configured rolling window (default: last 12 weeks).
- Deduplicate on `review_id`; drop empty `review_text`.
- Preserve original casing, spelling, and Hinglish for quotes — **never paraphrase a quote**.
- Normalize (lowercase, strip emoji/URLs) only for clustering/keyword detection, not for display.
- Keep `source_url` attached to every quote for auditability.
- Treat reviews as public but potentially sensitive: no names/phones/emails may be added to outputs.

---

## 5. System Overview

```
[reviews CSV]
      │
      ▼
(1) INGEST & NORMALIZE ──► clean rows, date window, dedupe
      │
      ▼
(2) REVIEW INTELLIGENCE ──► ≤5 themes, top 3, 3 verbatim quotes,
      │                     1 detected fee confusion
      ▼
(3a) WEEKLY PRODUCT PULSE (≤250 words)   (3b) FEE EXPLAINER (≤6 bullets,
      │                                        2 links, Last checked:)
      └──────────────┬──────────────────────────┘
                     ▼
             [ PREVIEW / REVIEW UI ]
                     │
             APPROVAL GATE (Approve / Reject / Edit)
                     │  only on Approve
          ┌──────────┴──────────┐
          ▼                     ▼
  MCP: append to Doc    MCP: create Email DRAFT
  (structured record)   (subject + body, no send)
```

---

## 6. Functional Requirements

### FR-1 — Review Intelligence Layer

| ID | Requirement | Priority |
|---|---|---|
| FR-1.1 | Ingest the CSV defined in §4 and validate required columns; fail loudly on schema drift. | Must |
| FR-1.2 | Apply a configurable rolling window (8–12 weeks, default 12) and report the exact window used. | Must |
| FR-1.3 | Cluster reviews into **at most 5** themes using an LLM-assisted or embedding-based method; merge/split until the count is ≤5. Every review must map to exactly one theme or be explicitly labeled `other/noise`. | Must |
| FR-1.4 | For each theme output: `theme_name`, `review_count`, `share_pct`, `avg_rating`, `sentiment` (positive/negative/mixed), and a one-line description. | Must |
| FR-1.5 | Rank and expose the **top 3 themes** by a documented rule (default: count of negative/low-rating reviews, tie-broken by total volume). | Must |
| FR-1.6 | Extract exactly **3 real user quotes**, each with `review_id`, `source`, `date`, `rating`, `text`, `source_url`, and the theme it supports. Prefer quotes that illustrate the top themes and the fee confusion. | Must |
| FR-1.7 | Detect **1 recurring fee/charge confusion** by scanning fee-related language (e.g. brokerage, AMC/maintenance, "hidden charges", exit load, GST/STT/DP, withdrawal charges) and selecting the issue with the highest recurrence + clearest misunderstanding. Output: `identified_fee_issue`, `evidence_count`, `example_quote_ids`, and a plain-language statement of the misunderstanding. | Must |
| FR-1.8 | The detected fee issue **must be derived from the reviews** — the pipeline must not substitute a generic example. If no fee confusion clears a minimum evidence threshold, return `none_detected` and skip FR-3 with a visible reason. | Must |
| FR-1.9 | Persist intermediate insights (theme assignment table + quote list) for audit. | Should |

**Evidence from the supplied dataset (to be confirmed by the pipeline at runtime):** 362 reviews mention a charge/fee term and 172 explicitly mention *brokerage/broker*. The recurring confusion is not "is there a fee at all" but **how brokerage is applied** — users simultaneously praise "no AMC / no hidden charges" and complain about "₹20 per order", charges on both buy and sell, intraday order costs, and withdrawal-based deductions. This is the candidate fee issue for Step 3.

### FR-2 — Weekly Product Pulse (Internal Output)

| ID | Requirement | Priority |
|---|---|---|
| FR-2.1 | Generate a structured Markdown note of **≤250 words** (excluding headings/labels; enforce with a word-count check). | Must |
| FR-2.2 | The note must contain these labeled sections in order: **Summary of top themes**, **Supporting user quotes**, **Key observation (what's going wrong / trending)**, **3 action ideas for the product team**. | Must |
| FR-2.3 | Summary must reference the top 3 themes from FR-1.5 with counts/shares. | Must |
| FR-2.4 | Quotes must be copied verbatim from FR-1.6, attributed with source + date, and include a link or review ID. | Must |
| FR-2.5 | Key observation must describe a trend or mismatch grounded in the data (e.g. "AMC-free perception coexists with brokerage frustration"). | Must |
| FR-2.6 | Exactly **3 action ideas**, each concrete and product-team-owned (e.g. in-app charge preview, fee transparency tooltip, intraday plan experiment). | Must |
| FR-2.7 | Output must be reproducible from a saved seed/config and include the date window in the header. | Should |

### FR-3 — Fee Explainer (Derived from Insights)

| ID | Requirement | Priority |
|---|---|---|
| FR-3.1 | Use the **specific** `identified_fee_issue` from FR-1.7 as the sole subject. Do not explain a different fee. | Must |
| FR-3.2 | Produce **≤6 bullet points** explaining the fee clearly (what it is, when it applies, how it is calculated, what users commonly get wrong, where to verify, what to do if charged unexpectedly). | Must |
| FR-3.3 | Tone is **neutral and facts-only**: no marketing language, no blame, no promises, no speculation, no legal advice. | Must |
| FR-3.4 | Include **exactly 2 official source links** relevant to the identified fee (Groww official pricing/charge page + an official regulator/exchange or Groww help-center source). Links must be real and clickable. | Must |
| FR-3.5 | Include the literal line **`Last checked: <YYYY-MM-DD>`** using the run date. | Must |
| FR-3.6 | If official links cannot be verified, mark the explainer `needs_source_verification` and keep the approval gate enabled — never fabricate a URL. | Must |
| FR-3.7 | The explainer must be reusable verbatim as a support snippet (standalone, no internal jargon). | Should |

### FR-4 — Approval-Gated MCP Actions

| ID | Requirement | Priority |
|---|---|---|
| FR-4.1 | After both outputs are generated, present a **preview** containing the pulse, the explainer, and the exact payloads that will be written. | Must |
| FR-4.2 | Display a **user approval step before any action**: `Approve`, `Reject`, or `Edit then approve`. Default state is **blocked**. | Must |
| FR-4.3 | No MCP tool call may execute unless an explicit approval event with the approver identity + timestamp has been recorded. | Must |
| FR-4.4 | On approval, **append** (never overwrite) a record to a Notes/Doc with exactly these fields: `date`, `top_themes`, `weekly_pulse`, `identified_fee_issue`, `explanation_bullets`, `source_links`. | Must |
| FR-4.5 | On approval, create an **email draft** with subject `Weekly Product Pulse + Customer Clarification — <date/week>` and a body containing (1) the weekly product pulse and (2) the fee explanation formatted as a reusable support snippet. | Must |
| FR-4.6 | Email action is **draft-only — no auto-send**. The system must not call any send/submit endpoint. | Must |
| FR-4.7 | Log every gate event (requested, approved/rejected, tool called, result, approver, timestamp) to an audit trail. | Must |
| FR-4.8 | On reject, leave Notes/Doc and email unchanged and return to preview. | Must |

**Permitted implementation options (per problem statement):** Zapier/Make, LLM function calling, or a simple simulated approval step (button/input prompt). Minimum bar is a visible approval step before action. This PRD assumes a **simulated approval gate + MCP-style tool adapters** for the prototype.

---

## 7. Output Data Contracts

### 7.1 Notes/Doc appended record

```json
{
  "date": "2026-12-21",
  "top_themes": [
    { "theme": "Brokerage / hidden charges", "review_count": 0, "share_pct": 0, "sentiment": "negative" },
    { "theme": "…", "review_count": 0, "share_pct": 0, "sentiment": "…" },
    { "theme": "…", "review_count": 0, "share_pct": 0, "sentiment": "…" }
  ],
  "weekly_pulse": "…Markdown string, ≤250 words…",
  "identified_fee_issue": "…specific confusion derived from reviews…",
  "explanation_bullets": ["…", "…"],
  "source_links": ["…official URL 1…", "…official URL 2…"]
}
```

### 7.2 Email draft

```
Subject: Weekly Product Pulse + Customer Clarification — 2026-12-21

Body:
<Weekly product pulse — full text>

--- Reusable support snippet ---
<Fee explanation bullets>
Last checked: 2026-12-21
Sources:
1. <official URL 1>
2. <official URL 2>
```

### 7.3 Insight record (internal audit)

```json
{
  "run_id": "...",
  "window_start": "2026-09-28",
  "window_end": "2026-12-20",
  "total_reviews": 10606,
  "themes": [{ "theme": "...", "review_count": 0, "avg_rating": 0, "sentiment": "..." }],
  "top_3": ["...", "...", "..."],
  "quotes": [
    { "review_id": "...", "source": "Google Play", "date": "...", "rating": 0,
      "text": "...verbatim...", "source_url": "...", "theme": "..." }
  ],
  "fee_issue": { "name": "...", "evidence_count": 0, "example_quote_ids": [] }
}
```

---

## 8. Non-Functional Requirements

| ID | Requirement |
|---|---|
| NFR-1 | **Word/limit enforcement:** automated checks for ≤5 themes, ≤250 pulse words, ≤6 bullets, exactly 3 quotes, exactly 2 source links. |
| NFR-2 | **Traceability:** every theme, quote, and fee claim links to `review_id` + `source_url`. |
| NFR-3 | **Quote fidelity:** quotes are byte-for-byte from `review_text`; no silent correction. |
| NFR-4 | **Safety:** approval gate is fail-closed; audit log is append-only. |
| NFR-5 | **Determinism:** same CSV + config + seed yields the same themes/quotes (LLM temperature near 0; record model + prompt version). |
| NFR-6 | **Performance:** full pipeline over 10k rows completes in a time suitable for a ≤3-minute demo. |
| NFR-7 | **Tone:** pulse is concise and factual; explainer is neutral and facts-only. |
| NFR-8 | **Privacy:** no PII added; review text treated as public but quoted minimally. |
| NFR-9 | **Portability:** outputs are Markdown/JSON so they can be saved as MD/PDF/Doc without lock-in. |

---

## 9. Acceptance Criteria (Traceability to Problem Statement)

| Problem statement requirement | Covered by | Acceptance test |
|---|---|---|
| 1 public reviews CSV (last 8–12 weeks) | FR-1.1, FR-1.2 | CSV loads; window reported within 8–12 weeks |
| Cluster into max 5 themes | FR-1.3, NFR-1 | Theme count ≤5 in output |
| Identify top 3 themes | FR-1.5 | Exactly 3 themes listed with counts |
| Extract 3 real user quotes | FR-1.6, NFR-3 | 3 quotes, each verbatim + linked |
| Highlight 1 recurring fee confusion | FR-1.7, FR-1.8 | One issue, derived from reviews, with evidence IDs |
| Weekly pulse ≤250 words, structured | FR-2.1–FR-2.7 | Word count ≤250; all 4 sections present |
| Fee explainer ≤6 bullets, neutral, 2 links, Last checked | FR-3.1–FR-3.7 | Automated checks pass; tone reviewed |
| Append to Notes/Doc with 6 fields | FR-4.4, §7.1 | Appended record has exact keys |
| Create email draft, no auto-send | FR-4.5, FR-4.6 | Draft exists; no send call in logs |
| Approval step before any action | FR-4.2, FR-4.3, FR-4.7 | Reject path makes zero writes; approve path logs approver |
| Prototype link or ≤3-min demo | §10 | Demo recorded or link provided |
| Pulse (MD/PDF/Doc) | §10 | File delivered |
| Notes/Doc snippet | §10 | Screenshot or text delivered |
| Email draft text/screenshot | §10 | Delivered |
| CSV sample | §4 | `groww_reviews.csv` present |
| Source list (4–6 URLs) | §10 | 4–6 real URLs listed |
| README (run / approval / fee issue) | §10 | README.md with all three sections |

---

## 10. Deliverables Checklist

- [ ] Working prototype link **or** ≤3-minute demo video
- [ ] Weekly product pulse (`weekly_pulse.md`, MD/PDF/Doc)
- [ ] Notes/Doc snippet showing the appended entry (screenshot or text)
- [ ] Email draft screenshot/text
- [ ] Reviews CSV sample (`groww_reviews.csv`)
- [ ] Source list (4–6 real URLs) — suggested starting set to verify:
  1. Groww pricing / brokerage charges — `https://groww.in/pricing`
  2. Groww help center (charges & taxes) — `https://groww.in/help`
  3. Groww mutual fund / exit load help — `https://groww.in/help/mutual-funds`
  4. SEBI investor education on brokerage & charges — `https://www.sebi.gov.in/`
  5. NSE circulars / investor guidance (official) — `https://www.nseindia.com/`
  6. BSE investor education (official) — `https://www.bseindia.com/`
- [ ] `README.md` containing:
  - **How to run** (commands, inputs, outputs)
  - **Where MCP approval happens** (preview → Approve/Reject → write)
  - **What fee issue was identified from reviews** (with evidence counts and quote IDs)

> Note: URLs above are candidate official sources and must be verified live before inclusion in the fee explainer (FR-3.6). The explainer itself uses exactly 2 of them.

---

## 11. Assumptions and Dependencies

- The provided CSV is treated as the public review source of truth; no new scraping in v1.
- A simulated MCP layer (function-calling adapters with a local doc store and a local draft store) is acceptable for the prototype, as allowed by the problem statement.
- The approve/reject decision is simulated by a human operator in the demo UI or CLI prompt.
- "Notes/Doc" and "Email draft" are simulated local records unless real integrations are configured; the payload shape is identical either way.
- Review dates are recent enough (2026-09-28 → 2026-12-20) to represent "recent user reviews".

---

## 12. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| LLM invents a fee scenario | FR-1.8 forces the issue to come from detected evidence; log quote IDs; reject if none |
| More than 5 themes | FR-1.3 merge step + NFR-1 automated count check |
| Quote misquoted | FR-1.6 stores raw `review_text`; NFR-3 verbatim check |
| Explainers state incorrect fee facts | Exactly 2 verified official links, neutral tone, `Last checked:`, human approval |
| Accidental auto-send | FR-4.6 forbids send endpoints; gate is fail-closed; audit log |
| Noisy/short reviews ("good", emoji) | Cluster as `noise`, never quote; rank themes on substantive reviews |
| Non-English/Hinglish reviews | Keep verbatim for quotes; normalize only for keyword detection; do not translate quotes |

---

## 13. Open Questions

1. Should the default rolling window be 12 weeks or 8 weeks for the weekly pulse? (Default proposed: 12 weeks with a note on the most recent 7 days.)
2. Should `top_themes` in the doc payload include counts/shares, or theme names only? (Proposed: full objects as in §7.1.)
3. Should the demo use a real Notion/Gmail integration or the simulated local store? (Proposed: simulated, with adapters ready.)
4. What is the minimum evidence threshold for declaring a fee confusion? (Proposed: ≥10 substantive mentions across ≥3 distinct reviews; tune after first run.)

---

## 14. Definition of Done

The workflow is complete when: a single run over `groww_reviews.csv` produces a traceable 3-theme insight set with 3 verbatim quotes and one review-derived fee issue; a ≤250-word structured pulse and a ≤6-bullet neutral explainer with 2 verified official links and `Last checked:` are generated; both are previewed behind an approval gate; and only after explicit approval are the six-field record appended to a doc and a draft-only email created — with all deliverables in §10 present and the README explaining run steps, the approval point, and the identified fee issue.
