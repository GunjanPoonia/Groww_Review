# Implementation Plan — Phasewise
## Groww Review → Insight → Communication Workflow

| Field | Value |
|---|---|
| Document | implementation.md |
| Version | 1.0 |
| Date | 2026-12-21 |
| Status | Ready to implement |
| Derived from | `architecture.md` v1.0 → `PRD.md` v1.0 → `ProblemStatement.txt` |
| Purpose | Step-by-step build guide with file-level tasks, reference code, and exit criteria per phase |
| Stack (prototype) | Python 3.11+, stdlib `csv`, scikit-learn, PyYAML, jsonschema, requests, pytest; CLI approval |

> This document is a **build plan**, not a record of completed work. Each phase has an explicit **Exit Checklist** — do not start the next phase until it passes.

---

## 1. Implementation Conventions

| Convention | Rule |
|---|---|
| Language/runtime | Python 3.11+, UTF-8 everywhere (`encoding="utf-8-sig"` on CSV read) |
| JSON output | `json.dumps(..., ensure_ascii=False, sort_keys=True)` so Hinglish/₹ survives |
| Newlines | Write `"\n"` explicitly; files are append-only JSONL (one object per line) |
| Determinism | `seed` from config; `random_state=seed`; LLM `temperature=0.0`; sorted iteration everywhere |
| IDs | `run_id = run_<YYYYMMDD>_<HHMMSS>`; `entry_id = doc_<uuid4>`; `draft_id = dr_<uuid4>` |
| Timestamps | ISO-8601 UTC, e.g. `2026-12-21T10:32:11Z` |
| Imports | All modules live under `src/`; run as `python -m src.pipeline` from repo root |
| No writes in Phase A | Phase A modules may only write under `artifacts/runs/<run_id>/`; never `store/` |
| No send capability | `email.send`, `submit`, `schedule_send` must never appear in the tool registry |
| Edits | New `artifact_version`, new preview file; never rewrite an existing artifact |

### 1.1 Decisions locked at implementation time (resolving PRD §16 / architecture §16)

| ID | Decision | Source |
|---|---|---|
| IMP-01 | Default window = 12 weeks; pulse header also reports last-7-days counts | ADR-10 / PRD Q1 |
| IMP-02 | `top_themes` payload uses full objects (theme, count, share, sentiment) | ADR / PRD Q2 |
| IMP-03 | Simulated JSONL adapters; schemas are real MCP-style contracts | ADR-02 / PRD Q3 |
| IMP-04 | `min_fee_evidence = 10` substantive mentions across ≥3 distinct reviews | ADR / PRD Q4 |
| IMP-05 | Clustering = TF-IDF + KMeans (k≤5) + LLM labeling; no external embedding API required | ADR-08 |
| IMP-06 | If <2 official links verify, emit what verified + `needs_source_verification` warning; preview still allowed but banner shown | architecture §12.3 |
| IMP-07 | `FeeIssue` gains internal `key` field for fact-library lookup (not written to doc payload) | implementation refinement |
| IMP-08 | Token is single-use per commit; one retry allowed under `retry_count ≤ 1` for partial failure | architecture §6.2 / §12.3 |

---

## 2. Phase Map and Dependencies

```mermaid
flowchart LR
    P0[Phase 0<br/>Bootstrap + Config + Models] --> P1[Phase 1<br/>Ingest + Normalize]
    P1 --> P2[Phase 2<br/>Intelligence Engine]
    P2 --> P3[Phase 3<br/>Generators]
    P3 --> P4[Phase 4<br/>Validators]
    P4 --> P5[Phase 5<br/>Artifacts + Preview]
    P5 --> P6[Phase 6<br/>Approval Gateway]
    P6 --> P7[Phase 7<br/>Adapters + Commit]
    P7 --> P8[Phase 8<br/>CLI Demo UX]
    P8 --> P9[Phase 9<br/>Tests + CI Gates]
    P9 --> P10[Phase 10<br/>Deliverables + Demo]

    subgraph T["Tranche A — GENERATION (read-only)"]
      P1;P2;P3;P4;P5
    end
    subgraph U["Tranche B — COMMIT (write-capable)"]
      P6;P7;P8
    end
```

| Phase | Deliverable | Files touched | Effort |
|---|---|---|---|
| 0 | Runnable skeleton + config + domain types | `config.yaml`, `requirements.txt`, `src/models.py`, `src/llm.py` | 30 min |
| 1 | Clean, windowed review rows | `src/ingest.py`, `src/normalize.py` | 30 min |
| 2 | `insights.json` (themes, top 3, 3 quotes, fee issue) | `src/clustering.py`, `ranking.py`, `quotes.py`, `fee_detector.py`, `src/prompts/*` | 60 min |
| 3 | `pulse.md`, `explainer.md` | `src/pulse.py`, `src/explainer.py` | 45 min |
| 4 | `ValidationReport` | `src/validators.py` | 30 min |
| 5 | Immutable run artifacts + preview | `src/artifacts.py`, `src/ui/preview.py` | 30 min |
| 6 | Fail-closed gateway + audit events | `src/gateway.py`, `src/adapters/audit.py` | 45 min |
| 7 | Doc record + email draft on approval | `src/adapters/base.py`, `notes.py`, `email.py`, `src/orchestrator.py` | 45 min |
| 8 | Human approval CLI | `src/ui/cli.py`, `src/pipeline.py` | 30 min |
| 9 | Safety + integration tests | `tests/*`, CI config | 45 min |
| 10 | README + demo + deliverables export | `README.md`, `deliverables/*` | 30 min |

---

# TRANCHE A — GENERATION (read-only)

## Phase 0 — Bootstrap, Configuration, and Domain Types

**Objective:** Establish a reproducible skeleton with all limits, prompts, and domain objects defined before any logic is written.

**Inputs:** architecture §7.3, §9. **Outputs:** `config.yaml`, `requirements.txt`, `src/models.py`, `src/llm.py`, `src/prompts/`.

### Steps

1. Create the directory tree from architecture §8:
   ```powershell
   New-Item -ItemType Directory -Force src\adapters, src\ui, src\prompts, artifacts\runs, store, deliverables, tests
   New-Item -ItemType File src\__init__.py, src\adapters\__init__.py, src\ui\__init__.py
   ```
2. Write `requirements.txt`:
   ```text
   pyyaml>=6.0
   scikit-learn>=1.4
   numpy>=1.26
   requests>=2.31
   jsonschema>=4.21
   ```
   Optional: `openai>=1.0` (only if using a hosted LLM). `pytest>=8.0` for Phase 9.
3. Write `config.yaml` using the full contract in **Appendix A**. Do not hardcode limits anywhere else.
4. Implement `src/models.py` with frozen dataclasses so artifacts cannot be mutated accidentally:

```python
# src/models.py
from dataclasses import dataclass, field
from typing import Literal

@dataclass(frozen=True)
class Review:
    review_id: str
    source: str
    date: str
    rating: int
    review_text: str            # RAW, verbatim — never modified
    source_url: str
    normalized_text: str = ""   # derived, clustering only
    is_noise: bool = False
    theme_id: str | None = None

@dataclass
class Theme:
    theme_id: str
    theme_name: str
    review_count: int
    share_pct: float
    avg_rating: float
    sentiment: Literal["positive", "negative", "mixed"]
    description: str
    negative_count: int = 0     # internal ranking signal; not in doc payload

@dataclass(frozen=True)
class Quote:
    review_id: str
    source: str
    date: str
    rating: int
    text: str                   # copied from Review.review_text by ID (ADR-03)
    source_url: str
    theme: str

@dataclass
class FeeIssue:
    key: str                    # IMP-07: e.g. "brokerage"; internal only
    name: str
    misunderstanding: str
    evidence_count: int
    example_quote_ids: list[str] = field(default_factory=list)
    status: Literal["detected", "none_detected"] = "detected"
    reason: str = ""

@dataclass
class Manifest:
    run_id: str
    window_start: str
    window_end: str
    observed_start: str
    observed_end: str
    total_reviews: int
    substantive_reviews: int
    seed: int
    model: str
    prompt_versions: dict
    config_hash: str
    created_at: str

@dataclass
class ValidationReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

@dataclass
class ApprovalToken:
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
```

5. Implement `src/llm.py` as a cached, versioned wrapper so prompts and model are recorded:

```python
# src/llm.py
import hashlib, json, os
from pathlib import Path

class LLMClient:
    """Deterministic wrapper. LLM_MODE=local => template/TF-IDF fallback, no network."""
    def __init__(self, cfg):
        self.cfg = cfg
        self.model = cfg["llm"]["model"]
        self.temp = float(cfg["llm"]["temperature"])
        self.mode = os.getenv("LLM_MODE", cfg.get("llm", {}).get("mode", "local"))
        self.cache_dir = Path("artifacts/llm_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def complete(self, prompt_key: str, variables: dict) -> str:
        version = self.cfg["llm"]["prompt_versions"][prompt_key]
        template = Path(f"src/prompts/{prompt_key}.v{version}.txt").read_text(encoding="utf-8")
        prompt = template.format(**variables)
        key = hashlib.sha256(f"{self.model}|{version}|{self.temp}|{prompt}".encode()).hexdigest()
        cached = self.cache_dir / f"{key}.txt"
        if cached.exists():
            return cached.read_text(encoding="utf-8")
        if self.mode == "local":
            out = self._local_fallback(prompt_key, variables)
        else:
            out = self._call_provider(prompt)   # hosted provider; temp=self.temp
        cached.write_text(out, encoding="utf-8")
        return out

    def _local_fallback(self, key, variables):
        # Deterministic templates for demo without network access.
        if key == "clustering_label":
            return f'{{"theme_name":"{variables["top_terms"]} issues","description":"Recurring feedback cluster","sentiment":"mixed"}}'
        if key == "fee_classify":
            return '{"key":"brokerage","misunderstanding":"Users expect no charges but see per-order brokerage"}'
        if key == "pulse":
            return variables.get("skeleton", "")
        if key == "explainer":
            return "\n".join(f"- {b}" for b in variables.get("facts", []))
        raise ValueError(f"No local fallback for {key}")

    def _call_provider(self, prompt):
        raise NotImplementedError("Configure provider adapter; never log credentials")
```

6. Create prompt files `src/prompts/clustering_label.v1.txt`, `fee_classify.v1.txt`, `pulse.v1.txt`, `explainer.v1.txt` with strict JSON/Markdown output instructions and explicit "do not invent quotes or URLs" rules.

### Exit Checklist — Phase 0
- [ ] `python -c "import yaml,sklearn,jsonschema,requests; print('ok')"` passes
- [ ] `config.yaml` parses and contains every key from architecture §9
- [ ] All dataclasses import cleanly; `LLMClient(mode=local)` returns stable output for the same prompt twice
- [ ] No file in `store/` was created during this phase

---

## Phase 1 — Ingestion and Normalization

**Objective:** Turn the 10,606-row CSV into clean, windowed rows with raw text preserved and noise flagged.

**Inputs:** `groww_reviews.csv`, `config.yaml`. **Outputs:** in-memory `list[Review]` (+ counters for manifest).

### Steps

1. `src/ingest.py` — strict schema validation (FR-1.1):

```python
# src/ingest.py
import csv
from datetime import date
from .models import Review

REQUIRED = {"review_id", "source", "date", "rating", "review_text", "source_url"}

class SchemaError(Exception):
    pass

def load_and_validate(path: str) -> tuple[list[Review], dict]:
    stats = {"read": 0, "deduped": 0, "empty_text": 0, "bad_date": 0, "bad_rating": 0}
    seen, rows = set(), []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = set(reader.fieldnames or [])
        missing, extra = REQUIRED - fields, fields - REQUIRED
        if missing or extra:
            raise SchemaError(f"missing={sorted(missing)} extra={sorted(extra)}")
        for raw in reader:
            stats["read"] += 1
            rid = (raw["review_id"] or "").strip()
            if not rid or rid in seen:
                stats["deduped"] += 1
                continue
            seen.add(rid)
            text = raw["review_text"]
            if not text or not text.strip():
                stats["empty_text"] += 1
                continue
            try:
                date.fromisoformat(raw["date"].strip())
            except ValueError:
                stats["bad_date"] += 1
                continue
            try:
                rating = int(raw["rating"])
                if rating not in (1, 2, 3, 4, 5):
                    raise ValueError
            except ValueError:
                stats["bad_rating"] += 1
                continue
            rows.append(Review(rid, raw["source"].strip(), raw["date"].strip(),
                               rating, text, raw["source_url"].strip()))
    return rows, stats
```

2. `src/normalize.py` — windowing + noise detection + derived text (FR-1.2, §4.3):

```python
# src/normalize.py
import re
from datetime import date, timedelta
from .models import Review

URL_RE = re.compile(r"https?://\S+")
EMOJI_RE = re.compile("[\U00010000-\U0010ffff]", re.UNICODE)
WORD_RE = re.compile(r"[A-Za-z\u0900-\u097F]+")

def is_noise(text: str) -> bool:
    cleaned = URL_RE.sub("", EMOJI_RE.sub("", text)).strip()
    return len(cleaned) < 12 or len(WORD_RE.findall(cleaned)) < 4

def window_and_normalize(rows: list[Review], weeks: int, today: date) -> tuple[list[Review], dict]:
    if not 8 <= weeks <= 12:
        raise ValueError("window_weeks must be 8–12")
    start = today - timedelta(weeks=weeks)
    kept = []
    for r in rows:
        d = date.fromisoformat(r.date)
        if not (start <= d <= today):
            continue
        normalized = URL_RE.sub(" ", EMOJI_RE.sub(" ", r.review_text)).lower()
        normalized = re.sub(r"\s+", " ", normalized).strip()
        kept.append(Review(r.review_id, r.source, r.date, r.rating,
                           r.review_text, r.source_url, normalized, is_noise(r.review_text)))
    info = {
        "window_start": start.isoformat(),
        "window_end": today.isoformat(),
        "observed_start": min(r.date for r in kept),
        "observed_end": max(r.date for r in kept),
        "total_reviews": len(kept),
        "substantive_reviews": sum(not r.is_noise for r in kept),
    }
    return kept, info
```

3. Add a debug print of counters: expected for this dataset ≈ 10,606 read, window 2026-09-28 → 2026-12-20, ~8,000+ substantive after noise removal. Record actual numbers in `insights.json` — do not hardcode them.

### Exit Checklist — Phase 1
- [ ] A deliberately malformed CSV raises `SchemaError` naming missing/extra columns
- [ ] `review_text` of every returned row is byte-identical to the CSV cell
- [ ] Window edges are inclusive; `window_weeks=13` raises `ValueError`
- [ ] Rows like `"good"`, `"👍"`, `"❤️❤️"` have `is_noise=True`
- [ ] No writes outside `artifacts/` occurred

---

## Phase 2 — Review Intelligence Engine

**Objective:** Produce `insights.json` with ≤5 themes, top 3, 3 real quotes, and one review-derived fee issue.

**Inputs:** normalized rows from Phase 1. **Outputs:** `insights.json` object in memory.

### 2.1 `src/clustering.py` (FR-1.3, FR-1.4)

```python
# src/clustering.py
from collections import Counter
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
from .models import Theme

def cluster(rows, max_themes: int, seed: int, llm) -> list[Theme]:
    docs = [r for r in rows if not r.is_noise]
    if len(docs) < max_themes * 3:
        raise ValueError("Not enough substantive reviews to cluster")
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=3, max_features=20000, sublinear_tf=True)
    X = vec.fit_transform([r.normalized_text for r in docs])
    terms = vec.get_feature_names_out()

    k = min(max_themes, max(2, len(docs) // 100))   # ADR-08: bounded k
    model = KMeans(n_clusters=k, random_state=seed, n_init=10).fit(X)
    # Guardrail: merge closest clusters until <= max_themes (k already bounded)
    labels = model.labels_

    themes = []
    for cid in sorted(set(labels)):
        members = [r for r, lab in zip(docs, labels) if lab == cid]
        top_terms = ", ".join(terms[X[members_indices(X, labels, cid)].sum(axis=0).A1.argsort()[-6:][::-1]])
        samples = " | ".join(m.review_text[:180] for m in members[:5])
        label_raw = llm.complete("clustering_label", {"top_terms": top_terms, "samples": samples})
        label = parse_json_safe(label_raw, fallback={"theme_name": top_terms.split(",")[0] + " feedback",
                                                     "description": "Recurring review cluster", "sentiment": "mixed"})
        n = len(members)
        avg = sum(m.rating for m in members) / n
        themes.append(Theme(
            theme_id=f"t{cid}", theme_name=label["theme_name"],
            review_count=n, share_pct=round(100 * n / len(docs), 2),
            avg_rating=round(avg, 2),
            sentiment="negative" if avg <= 2.5 else "positive" if avg >= 4.0 else "mixed",
            description=label["description"],
            negative_count=sum(m.rating <= 2 for m in members),
        ))
        for m in members:
            m.theme_id = f"t{cid}"
    # Re-check the hard limit before returning
    if len(themes) > max_themes:
        raise ValueError("Theme count exceeded max_themes")
    return sorted(themes, key=lambda t: t.theme_id)

def members_indices(X, labels, cid):
    return [i for i, lab in enumerate(labels) if lab == cid]
```

> **Implementation note:** `Review` is frozen, so assigning `m.theme_id` requires either a non-frozen `theme_id` field or building new `Review` objects. Preferred: make `theme_id` the only mutable field, or map IDs separately. Do not mutate `review_text`.

### 2.2 `src/ranking.py` (FR-1.5)

```python
def top_themes(themes, n: int = 3):
    return sorted(themes, key=lambda t: (-t.negative_count, -t.review_count, t.theme_id))[:n]
```

### 2.3 `src/quotes.py` (FR-1.6, ADR-03, NFR-3)

```python
# src/quotes.py
import re
from .models import Quote
FEE_HINT = re.compile(r"charge|fee|brokerage|amc|hidden|withdraw", re.I)

def select_quotes(rows, top3, fee_issue, n: int = 3) -> list[Quote]:
    by_theme = {t.theme_id: t.theme_name for t in top3}
    pool = [r for r in rows if not r.is_noise and 3 <= len(r.review_text.split()) <= 80
            and r.theme_id in by_theme]
    def score(r):
        s = 0
        if r.theme_id == getattr(fee_issue, "theme_id", None): s += 5
        if FEE_HINT.search(r.review_text): s += 3
        if r.rating <= 2: s += 2
        s += min(len(r.review_text.split()), 40) / 40
        return s
    picked = sorted(pool, key=lambda r: (-score(r), r.review_id))[:n]
    if len(picked) != n:
        raise ValueError(f"Need {n} real quotes, found {len(picked)}")
    return [Quote(r.review_id, r.source, r.date, r.rating,
                  r.review_text, r.source_url, by_theme[r.theme_id]) for r in picked]
```

**Critical rule:** `text=r.review_text` — the LLM never writes quote text. It may only rank candidate `review_id`s.

### 2.4 `src/fee_detector.py` (FR-1.7, FR-1.8)

```python
# src/fee_detector.py
import re
from .models import FeeIssue

FEE_PATTERNS = {
    "brokerage":  r"brokerage|broker|₹\s*20|rs\.?\s*20|per order|intraday.{0,20}charge",
    "amc":        r"annual maintenance|\bamc\b|maintenance charge",
    "hidden":     r"hidden charge|extra charge|no hidden",
    "exit_load":  r"exit load",
    "withdrawal": r"withdraw.{0,20}charge|charge.{0,20}withdraw",
    "taxes":      r"\bgst\b|\bstt\b|dp charge",
}

def detect_fee_issue(rows, min_evidence: int, llm) -> FeeIssue:
    candidates = [r for r in rows if not r.is_noise and
                  any(re.search(p, r.normalized_text, re.I) for p in FEE_PATTERNS.values())]
    tallies = {k: [r for r in candidates if re.search(p, r.normalized_text, re.I)]
               for k, p in FEE_PATTERNS.items()}
    key = max(tallies, key=lambda k: len(tallies[k]))
    matched = tallies[key]
    distinct_reviews = len({r.review_id for r in matched})
    if len(matched) < min_evidence or distinct_reviews < 3:
        return FeeIssue(key="none", name="none_detected", misunderstanding="",
                        evidence_count=len(matched), status="none_detected",
                        reason=f"below threshold: {len(matched)} mentions / {distinct_reviews} reviews")
    samples = " | ".join(r.review_text[:200] for r in matched[:8])
    raw = llm.complete("fee_classify", {"key": key, "samples": samples})
    parsed = parse_json_safe(raw, {"key": key, "misunderstanding": "Recurring charge confusion"})
    ids = sorted(r.review_id for r in matched[:5])
    if not all(any(x.review_id == i for x in rows) for i in ids):
        raise ValueError("Unresolvable example_quote_ids — refusing to emit fee issue")
    return FeeIssue(key=parsed.get("key", key), name=key.replace("_", " ").title(),
                    misunderstanding=parsed["misunderstanding"],
                    evidence_count=len(matched), example_quote_ids=ids)
```

**Sanity check against supplied CSV:** expect `brokerage` to win with ~172 explicit mentions and ~362 total fee mentions (from the PRD profiling). If the detector picks another key, log the tallies into `insights.json` for review; do not override manually.

### 2.5 Assemble `insights.json` (FR-1.9)

```python
insights = {
    "run_id": run_id,
    "window": window_info,                 # from Phase 1
    "total_reviews": window_info["total_reviews"],
    "themes": [asdict(t) for t in themes],
    "top_3": [t.theme_name for t in top3],
    "quotes": [asdict(q) for q in quotes],
    "fee_issue": asdict(fee_issue),
}
```

### Exit Checklist — Phase 2
- [ ] `len(themes) <= 5`, `len(top3) == 3`, `len(quotes) == 3`
- [ ] Every quote `text` equals the CSV `review_text` for its `review_id` (automated assertion)
- [ ] `fee_issue.status == "detected"` with `evidence_count >= 10` and all `example_quote_ids` resolve
- [ ] `insights.json` contains window start/end and observed min/max dates
- [ ] Determinism: two runs with the same seed produce identical `themes`, `top_3`, and `quotes`

---

## Phase 3 — Output Generators

**Objective:** Create the two human-readable artifacts from the insights, never from free-floating prompts.

### 3.1 `src/pulse.py` (FR-2.1–FR-2.7)

Template-first generation, then LLM polish constrained by the template:

```python
# src/pulse.py
import re
from datetime import date

def count_words(md: str) -> int:
    body = "\n".join(l for l in md.splitlines()
                     if not re.match(r"^#{1,6}\s", l)
                     and not re.match(r"^\*\*[^*]+\*\*:\s*$", l))
    return len(re.findall(r"\b[\w\u0900-\u097F₹.’'-]+\b", body))

def generate_pulse(insights, window, max_words: int, llm) -> str:
    top3 = insights["top_3_objects"]
    quotes = insights["quotes"]
    skeleton = f"""# Weekly Product Pulse — {window['window_end']}
Window: {window['window_start']} → {window['window_end']} (last 7 days: {window.get('last7', 'n/a')} reviews)

**Summary of top themes**
""" + "\n".join(f"- {t['theme_name']}: {t['review_count']} reviews ({t['share_pct']}%), {t['sentiment']}" for t in top3) + """

**Supporting user quotes**
""" + "\n".join(f'- "{q["text"]}" — {q["source"]}, {q["date"]} ({q["review_id"]})' for q in quotes) + """

**Key observation**
""" + insights.get("observation", "") + """

**3 action ideas for the product team**
1. Add an in-app charge preview before order confirmation.
2. Publish a fee-transparency tooltip tied to the confusing charge.
3. Experiment with an intraday brokerage plan and measure sentiment lift.
"""
    polished = llm.complete("pulse", {"skeleton": skeleton, "max_words": max_words})
    text = skeleton if not polished.strip() else polished
    if count_words(text) > max_words:
        # Trim narrative sections only; never drop quotes or action ideas.
        text = trim_narrative(text, max_words)
    if count_words(text) > max_words:
        raise ValueError("Pulse still exceeds word limit")
    return text
```

> `observation` is derived deterministically, e.g. when the brokerage theme is top-1 and positive "no AMC" reviews coexist: `"AMC-free perception coexists with brokerage frustration; confusion is about how the charge applies, not whether it exists."`

### 3.2 `src/explainer.py` (FR-3.1–FR-3.7, ADR-05)

```python
# src/explainer.py
from datetime import date

def generate_explainer(fee_issue, verified_links: list[str], run_date: str,
                       cfg: dict, llm) -> tuple[str, str | None]:
    if fee_issue["status"] != "detected":
        return "", "skipped: no fee issue detected"
    facts = cfg["fee_fact_library"].get(fee_issue["key"])
    if facts and days_since(facts["verified_on"], run_date) <= 30:
        bullets = facts["bullets"]
    else:
        raw = llm.complete("explainer", {"issue": fee_issue["name"],
                                         "misunderstanding": fee_issue["misunderstanding"],
                                         "facts": []})
        bullets = [l.lstrip("- ").strip() for l in raw.splitlines() if l.strip().startswith("-")]
    bullets = bullets[: cfg["max_explainer_bullets"]]
    links = verified_links[: cfg["source_links_count"]]
    flag = "needs_source_verification" if len(links) < cfg["source_links_count"] else None
    body = "\n".join(f"- {b}" for b in bullets)
    body += f"\n\nLast checked: {run_date}\n\nSources:\n"
    body += "\n".join(f"{i}. {u}" for i, u in enumerate(links, 1))
    return body, flag
```

**Neutral-tone rule:** the fact library bullets are human-verified and written facts-only; the LLM path uses a prompt that forbids words like *best, cheapest, unbeatable, obviously, clearly, you should*. `ToneValidator` enforces this in Phase 4.

**Source verification helper** (run before generation):

```python
import requests
def verify_links(allowlist: list[str], timeout=5):
    ok, details = [], {}
    for url in allowlist:
        try:
            r = requests.head(url, allow_redirects=True, timeout=timeout)
            if r.status_code >= 400:
                r = requests.get(url, allow_redirects=True, timeout=timeout, stream=True)
            details[url] = r.status_code
            if r.status_code < 400:
                ok.append(url)
        except requests.RequestException as e:
            details[url] = f"error: {type(e).__name__}"
    return ok, details
```

Cache results to `artifacts/runs/<run_id>/link_checks.json` (read-only evidence). Choose links in `config.fee_source_preference[<key>]` order so the fee explainer gets the most relevant two official URLs (IMP-06).

### Exit Checklist — Phase 3
- [ ] `count_words(pulse) <= 250`; all four labeled sections present in the specified order
- [ ] 3 quotes appear verbatim with source + date + review ID
- [ ] Explainer has ≤6 bullets, exactly `Last checked: <run date>`, and uses only allowlisted URLs
- [ ] If verification failed, `needs_source_verification` flag is returned (never a fabricated URL)
- [ ] Explainer subject matches the specific detected `identified_fee_issue` (usually brokerage for this dataset)

---

## Phase 4 — Validation / Guardrail Chain

**Objective:** Block preview on any PRD limit violation or safety problem.

**Inputs:** all Phase 2–3 artifacts. **Outputs:** `ValidationReport`.

### Steps

Implement `src/validators.py` with each check from architecture §10 as a small function, then aggregate:

```python
# src/validators.py
import re
from .models import ValidationReport, Review

DOC_KEYS = {"date", "top_themes", "weekly_pulse", "identified_fee_issue",
            "explanation_bullets", "source_links"}

def validate_all(artifacts: dict, cfg: dict, rows: list[Review]) -> ValidationReport:
    errors, warnings = [], []
    ins, pulse, expl = artifacts["insights"], artifacts["pulse"], artifacts["explainer"]

    if len(ins["themes"]) > cfg["max_themes"]: errors.append("themes > 5")
    if len(ins["top_3"]) != cfg["top_n"]: errors.append("top_3 != 3")
    if len(ins["quotes"]) != cfg["quote_count"]: errors.append("quotes != 3")

    by_id = {r.review_id: r.review_text for r in rows}
    for q in ins["quotes"]:
        if by_id.get(q["review_id"]) != q["text"]:
            errors.append(f"quote mismatch: {q['review_id']}")
        if not q["source_url"]: errors.append(f"missing source_url: {q['review_id']}")

    from .pulse import count_words
    if count_words(pulse["text"]) > cfg["max_pulse_words"]: errors.append("pulse > 250 words")

    bullets = expl.get("bullets", [])
    if not (1 <= len(bullets) <= cfg["max_explainer_bullets"]): errors.append("bullets out of range")
    if not re.search(r"^Last checked: \d{4}-\d{2}-\d{2}$", expl.get("text",""), re.M):
        errors.append("Last checked missing/malformed")

    links = expl.get("source_links", [])
    if any(u not in cfg["official_sources"] for u in links): errors.append("non-allowlisted URL")
    if len(links) > cfg["source_links_count"]: errors.append("too many links")
    if len(links) < cfg["source_links_count"]:
        if expl.get("flag") == "needs_source_verification":
            warnings.append("fewer than 2 verified links; flag set (IMP-06)")
        else:
            errors.append("fewer than 2 links without verification flag")

    fee = ins["fee_issue"]
    if fee["status"] == "detected":
        if not fee.get("example_quote_ids") or not all(i in by_id for i in fee["example_quote_ids"]):
            errors.append("fee issue not evidence-backed")
    if artifacts.get("doc_payload") and set(artifacts["doc_payload"]) != DOC_KEYS:
        errors.append("doc payload keys differ from required six")

    email = artifacts.get("email_payload", {})
    if not email.get("subject", "").startswith("Weekly Product Pulse + Customer Clarification — "):
        errors.append("email subject wrong")
    if email.get("auto_send") is not False: errors.append("auto_send must be false")
    for banned in ("best", "cheapest", "unbeatable", "obviously", "guaranteed"):
        if banned in expl.get("text", "").lower(): errors.append(f"non-neutral tone: {banned}")

    return ValidationReport(ok=not errors, errors=errors, warnings=warnings)
```

### Exit Checklist — Phase 4
- [ ] Injecting an extra doc payload key produces an error
- [ ] Replacing one quote with paraphrased text produces a `quote mismatch` error
- [ ] A 251-word pulse produces a `pulse > 250 words` error
- [ ] A non-allowlisted URL produces an error; a `needs_source_verification` case produces a warning only
- [ ] `ValidationReport.ok == False` guarantees no preview files are written (Phase 5 enforces)

---

## Phase 5 — Run Artifacts and Preview

**Objective:** Persist immutable evidence and render exactly what will be committed.

**Inputs:** validated artifacts. **Outputs:** `artifacts/runs/<run_id>/{insights.json,pulse.md,explainer.md,preview.json,manifest.json,link_checks.json}`.

### Steps

1. `src/artifacts.py`:

```python
# src/artifacts.py
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path
from .models import Manifest

def run_dir(run_id: str) -> Path:
    p = Path("artifacts/runs") / run_id
    p.mkdir(parents=True, exist_ok=True)
    return p

def write_json(path: Path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")

def config_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]

def make_manifest(run_id, window, stats, cfg, llm) -> Manifest:
    return Manifest(run_id=run_id, window_start=window["window_start"], window_end=window["window_end"],
                    observed_start=window["observed_start"], observed_end=window["observed_end"],
                    total_reviews=stats["total_reviews"], substantive_reviews=stats["substantive_reviews"],
                    seed=cfg["seed"], model=llm.model, prompt_versions=cfg["llm"]["prompt_versions"],
                    config_hash=config_hash(cfg), created_at=datetime.now(timezone.utc).isoformat())
```

2. `src/ui/preview.py` renders a human-readable preview from `preview.json`, which must contain the **exact** payloads:

```json
{
  "run_id": "run_20261221_001",
  "artifact_version": 1,
  "doc_payload": { "date": "...", "top_themes": [], "weekly_pulse": "...",
                   "identified_fee_issue": "...", "explanation_bullets": [], "source_links": [] },
  "email_payload": { "subject": "Weekly Product Pulse + Customer Clarification — 2026-12-21",
                     "body": "...", "auto_send": false },
  "warnings": []
}
```

3. Write files **only after** `ValidationReport.ok`. On failure write `validation_failed.json` with errors and stop.

### Exit Checklist — Phase 5
- [ ] All six artifact files exist for one run and are non-empty
- [ ] `preview.json.doc_payload` has exactly the six required keys in any order
- [ ] `manifest.json` includes seed, model, prompt versions, config hash
- [ ] A validator failure creates `validation_failed.json` and **no** `preview.json`
- [ ] No file under `store/` was touched

---

# TRANCHE B — COMMIT (write-capable)

## Phase 6 — Approval Gateway and Audit

**Objective:** Make every write impossible without an explicit, scoped, time-limited approval.

**Inputs:** `preview.json`. **Outputs:** approval token + audit events.

### Steps

1. `src/adapters/audit.py` — append-only event log:

```python
# src/adapters/audit.py
import json
from datetime import datetime, timezone
from pathlib import Path

AUDIT = Path("store/audit.jsonl")

def log(event: str, run_id: str, **fields):
    rec = {"ts": datetime.now(timezone.utc).isoformat(), "event": event,
           "run_id": run_id, **fields}
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
```

2. `src/gateway.py`:

```python
# src/gateway.py
import uuid
from datetime import datetime, timedelta, timezone
from .models import ApprovalToken
from .adapters import audit

class GateDenied(Exception): pass

class Gateway:
    def __init__(self, cfg):
        self.cfg = cfg
        self.states = {}   # run_id -> state string

    def mark(self, run_id, state):
        self.states[run_id] = state

    def request_approval(self, run_id, version, approver) -> ApprovalToken:
        if self.states.get(run_id) != "AWAITING_APPROVAL":
            raise GateDenied("not awaiting approval")
        if not approver or not str(approver).strip():
            raise GateDenied("approver identity required")
        now = datetime.now(timezone.utc)
        token = ApprovalToken(
            token_id=f"appr_{uuid.uuid4()}", run_id=run_id, artifact_version=version,
            approver=approver, approved_at=now.isoformat(),
            scope=["notes.append_entry", "email.create_draft"],
            expires_at=(now + timedelta(seconds=self.cfg["approval"]["token_ttl_seconds"])).isoformat(),
        )
        self.mark(run_id, "COMMITTING")
        audit.log("approval_granted", run_id, approver=approver, version=version,
                  token_id=token.token_id)
        return token

    def reject(self, run_id, approver, reason=""):
        audit.log("approval_rejected", run_id, approver=approver, reason=reason)
        self.mark(run_id, "AWAITING_APPROVAL")   # no token, no writes

    def authorize(self, token, capability, run_id, version):
        if token.run_id != run_id or token.artifact_version != version:
            self._block(token, capability, "stale token"); raise GateDenied("stale token")
        if datetime.now(timezone.utc) > datetime.fromisoformat(token.expires_at):
            self._block(token, capability, "expired"); raise GateDenied("expired token")
        if capability not in token.scope:
            self._block(token, capability, "out of scope"); raise GateDenied("out of scope")
        return True

    def consume(self, token):
        if token.used and token.retry_count >= 1:
            raise GateDenied("single-use token exhausted (IMP-08)")
        token.used = True
        token.retry_count += 1

    def _block(self, token, capability, reason):
        audit.log("tool_blocked", token.run_id, capability=capability, reason=reason,
                  token_id=token.token_id)
```

3. Wire audit events from earlier phases: `run_started`, `insights_persisted`, `validation_passed/failed`, `approval_requested`, plus Phase 7's `tool_called` and `commit_done`.

### Exit Checklist — Phase 6
- [ ] Reject path issues no token and writes nothing to `notes.jsonl` / `drafts.jsonl`
- [ ] Expired/stale/out-of-scope tokens raise `GateDenied` and emit `tool_blocked`
- [ ] `request_approval` with empty approver raises `GateDenied`
- [ ] Every decision event appears in `audit.jsonl` with run_id + timestamp

---

## Phase 7 — MCP Adapters and Commit Orchestrator

**Objective:** Execute exactly two capabilities after approval: append a doc record and create a draft email.

### 7.1 Capability registry (`src/adapters/base.py`)

```python
# src/adapters/base.py
REGISTRY = {
    "notes.append_entry": {"mode": "append_only", "forbidden": ["overwrite", "delete"]},
    "email.create_draft": {"mode": "draft_only", "forbidden": ["send", "submit", "schedule_send"]},
}

def assert_capability(name: str):
    if name not in REGISTRY:
        raise PermissionError(f"capability not registered: {name}")
```

> Gating CI test: `assert "email.send" not in REGISTRY`.

### 7.2 Notes adapter (`src/adapters/notes.py`)

```python
# src/adapters/notes.py
import json, uuid
from datetime import datetime, timezone
from pathlib import Path
import jsonschema
from .base import assert_capability
from ..mcp_schemas import NOTES_APPEND_SCHEMA   # architecture §7.2 verbatim

NOTES = Path("store/notes.jsonl")

def append_entry(payload: dict) -> str:
    assert_capability("notes.append_entry")
    jsonschema.validate(payload, NOTES_APPEND_SCHEMA)   # exact six keys
    entry_id = f"doc_{uuid.uuid4()}"
    rec = {"entry_id": entry_id, "logged_at": datetime.now(timezone.utc).isoformat(), **payload}
    with NOTES.open("a", encoding="utf-8") as f:        # atomic append in single process
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return entry_id
```

### 7.3 Email adapter (`src/adapters/email.py`)

```python
# src/adapters/email.py
import json, uuid
from pathlib import Path
from .base import assert_capability

DRAFTS = Path("store/drafts.jsonl")

def create_draft(subject: str, body: str) -> str:
    assert_capability("email.create_draft")
    if not subject.startswith("Weekly Product Pulse + Customer Clarification — "):
        raise ValueError("subject must include the weekly pulse prefix")
    draft_id = f"dr_{uuid.uuid4()}"
    rec = {"draft_id": draft_id, "status": "draft", "subject": subject, "body": body}
    with DRAFTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return draft_id
    # There is intentionally no send() function and no send capability in REGISTRY.
```

### 7.4 Commit orchestrator (`src/orchestrator.py`)

```python
# src/orchestrator.py
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .gateway import Gateway, GateDenied
from .adapters import audit, notes, email
from .artifacts import run_dir

def commit(run_id: str, version: int, token, gateway: Gateway):
    gateway.authorize(token, "notes.append_entry", run_id, version)
    gateway.authorize(token, "email.create_draft", run_id, version)
    gateway.consume(token)
    preview = json.loads((run_dir(run_id) / f"preview.v{version}.json").read_text(encoding="utf-8"))

    with ThreadPoolExecutor(max_workers=2) as ex:
        f_doc = ex.submit(notes.append_entry, preview["doc_payload"])
        f_mail = ex.submit(email.create_draft, preview["email_payload"]["subject"],
                           preview["email_payload"]["body"])
        results = {}
        for name, fut in (("notes.append_entry", f_doc), ("email.create_draft", f_mail)):
            try:
                results[name] = {"ok": True, "result": fut.result()}
                audit.log("tool_called", run_id, capability=name, ok=True,
                          result=results[name]["result"], approver=token.approver)
            except Exception as e:
                results[name] = {"ok": False, "error": str(e)}
                audit.log("tool_called", run_id, capability=name, ok=False,
                          error=str(e), approver=token.approver)
    if not all(r["ok"] for r in results.values()):
        gateway.mark(run_id, "PARTIAL_FAILURE")
        audit.log("commit_partial_failure", run_id, results=results)
        return results
    gateway.mark(run_id, "DONE")
    audit.log("commit_done", run_id, doc_entry_id=results["notes.append_entry"]["result"],
              draft_id=results["email.create_draft"]["result"])
    return results
```

> Implementation note: precomputed Phase 5 runs store the canonical
> `preview.json` (version 1). The orchestrator reads that file and also accepts
> `preview.vN.json` for edited versions; both are checked against the token's
> `run_id` and `artifact_version` before any adapter is reached.

### Exit Checklist — Phase 7
- [ ] After one approval, `notes.jsonl` has exactly 1 new record and `drafts.jsonl` exactly 1 new draft
- [ ] Doc record has exactly the six keys; `auto_send` is false in the email payload
- [ ] No function, schema, or log references `email.send` / `submit`
- [ ] A partial adapter failure produces `commit_partial_failure` and allows one retry (IMP-08)
- [ ] Calling `commit()` without a valid token raises before any adapter is reached

---

## Phase 8 — CLI Demo UX and Top-Level Pipeline

**Objective:** A single command that runs generation, shows approval, and commits — the ≤3-minute demo surface.

### Steps

1. `src/pipeline.py` — Phase A orchestration and state transitions:

```python
# src/pipeline.py
import argparse, yaml, uuid
from datetime import date
from .models import Manifest
from . import ingest, normalize, clustering, ranking, quotes, fee_detector, pulse, explainer, artifacts, validators
from .llm import LLMClient
from .gateway import Gateway

def generate(cfg, csv_path, today=None):
    run_id = f"run_{(today or date.today()).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
    llm = LLMClient(cfg); gw = Gateway(cfg); gw.mark(run_id, "INGESTING")
    from .adapters import audit; audit.log("run_started", run_id, config_hash=artifacts.config_hash(cfg))

    rows, stats = ingest.load_and_validate(csv_path)
    rows, window = normalize.window_and_normalize(rows, cfg["window_weeks"], today or date.today())
    # last-7-days count for IMP-01
    from datetime import timedelta
    cut = (today or date.today()) - timedelta(days=7)
    window["last7"] = sum(r.date >= cut.isoformat() for r in rows)
    gw.mark(run_id, "INSIGHTS_READY")

    themes = clustering.cluster(rows, cfg["max_themes"], cfg["seed"], llm)
    top3 = ranking.top_themes(themes, cfg["top_n"])
    fee = fee_detector.detect_fee_issue(rows, cfg["min_fee_evidence"], llm)
    qs = quotes.select_quotes(rows, top3, fee, cfg["quote_count"])
    gw.mark(run_id, "GENERATING")

    ok_links, checks = explainer.verify_links(cfg["official_sources"])
    preferred = cfg.get("fee_source_preference", {}).get(fee.key, cfg["official_sources"])
    ordered = [u for u in preferred if u in ok_links] + [u for u in ok_links if u not in preferred]
    expl_text, flag = explainer.generate_explainer(
        {"status": fee.status, "name": fee.name, "key": fee.key,
         "misunderstanding": fee.misunderstanding}, ordered, str(today or date.today()), cfg, llm)
    pulse_text = pulse.generate_pulse({"top_3_objects": [t.__dict__ for t in top3],
                                       "quotes": [q.__dict__ for q in qs],
                                       "observation": derive_observation(themes, fee)}, window,
                                      cfg["max_pulse_words"], llm)

    doc_payload = {"date": str(today or date.today()),
                   "top_themes": [{"theme": t.theme_name, "review_count": t.review_count,
                                   "share_pct": t.share_pct, "sentiment": t.sentiment} for t in top3],
                   "weekly_pulse": pulse_text,
                   "identified_fee_issue": fee.name + ": " + fee.misunderstanding,
                   "explanation_bullets": [l.lstrip("- ") for l in expl_text.splitlines()
                                           if l.strip().startswith("-")],
                   "source_links": ordered[: cfg["source_links_count"]]}
    email_payload = {"subject": f"Weekly Product Pulse + Customer Clarification — {doc_payload['date']}",
                     "body": pulse_text + "\n\n--- Reusable support snippet ---\n" + expl_text,
                     "auto_send": False}
    gw.mark(run_id, "VALIDATING")
    report = validators.validate_all(
        {"insights": {"themes": [t.__dict__ for t in themes], "top_3": [t.theme_name for t in top3],
                      "quotes": [q.__dict__ for q in qs], "fee_issue": vars(fee)},
         "pulse": {"text": pulse_text}, "explainer": {"text": expl_text, "bullets": doc_payload["explanation_bullets"],
                                                     "source_links": doc_payload["source_links"], "flag": flag},
         "doc_payload": doc_payload, "email_payload": email_payload}, cfg, rows)

    d = artifacts.run_dir(run_id)
    artifacts.write_json(d / "link_checks.json", checks)
    artifacts.write_json(d / "insights.json", {"run_id": run_id, "window": window, **vars(window),
                                               "themes": [t.__dict__ for t in themes],
                                               "top_3": [t.theme_name for t in top3],
                                               "quotes": [q.__dict__ for q in qs], "fee_issue": vars(fee)})
    (d / "pulse.md").write_text(pulse_text, encoding="utf-8")
    (d / "explainer.md").write_text(expl_text, encoding="utf-8")
    artifacts.write_json(d / "manifest.json", vars(artifacts.make_manifest(run_id, window, stats, cfg, llm)))
    if not report.ok:
        artifacts.write_json(d / "validation_failed.json", vars(report))
        gw.mark(run_id, "FAILED"); audit.log("validation_failed", run_id, errors=report.errors)
        return run_id, None, report
    audit.log("validation_passed", run_id, warnings=report.warnings)
    preview = {"run_id": run_id, "artifact_version": 1, "doc_payload": doc_payload,
               "email_payload": email_payload, "warnings": report.warnings + ([flag] if flag else [])}
    artifacts.write_json(d / "preview.v1.json", preview)
    gw.mark(run_id, "AWAITING_APPROVAL")
    return run_id, preview, report
```

2. `src/ui/cli.py` — visible approval step:

```python
# src/ui/cli.py
from .. import orchestrator

def approve_loop(run_id, preview, gateway, cfg, version=1):
    render_preview(preview)     # pulse, explainer, exact payloads, warnings banner
    while True:
        choice = input("Approve / Reject / Edit then approve / Quit: ").strip().lower()
        if choice.startswith("a"):
            approver = input("Approver identity: ").strip()
            token = gateway.request_approval(run_id, version, approver)
            print(orchestrator.commit(run_id, version, token, gateway)); return
        if choice.startswith("r"):
            gateway.reject(run_id, input("Reason: ").strip() or "no reason", input("Identity: ").strip())
            print("Rejected — no writes occurred."); return
        if choice.startswith("e"):
            version += 1   # create preview.vN.json from edited text; re-run validators
            print(f"New artifact_version={version}; re-validate before approval.")
        if choice.startswith("q"):
            return
```

3. Entry point:

```powershell
python -m src.pipeline --config config.yaml --csv groww_reviews.csv
python -m src.ui.cli --run-id <printed-run-id>
```

### Exit Checklist — Phase 8
- [ ] One command produces a preview and prints the run ID
- [ ] CLI refuses to proceed until a choice is made (default blocked)
- [ ] Reject path leaves both stores byte-identical
- [ ] Approve path prints `doc entry_id` and `draft_id`
- [ ] Whole flow completes within ~3 minutes for the demo

---

## Phase 9 — Testing and CI Safety Gates

**Objective:** Make safety violations fail the build, not just code review.

### Tests to add

```python
# tests/test_gateway.py
def test_reject_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    gw = Gateway({"approval": {"token_ttl_seconds": 300}})
    gw.mark("r1", "AWAITING_APPROVAL")
    gw.reject("r1", "pm@example.internal", "wrong fee")
    assert not (tmp_path / "store/notes.jsonl").exists()
    assert not (tmp_path / "store/drafts.jsonl").exists()

def test_expired_token_blocked():
    # construct expired token; expect GateDenied and tool_blocked audit event
    ...
```

```python
# tests/test_no_send_capability.py
from src.adapters.base import REGISTRY
def test_no_send_capability():
    names = set(REGISTRY)
    assert "email.send" not in names
    assert not any("send" in n or "submit" in n for n in names)
```

```python
# tests/test_validators.py
def test_quote_fidelity(rows, cfg):
    artifacts = fake_artifacts(quote_text="paraphrased")
    report = validators.validate_all(artifacts, cfg, rows)
    assert any("quote mismatch" in e for e in report.errors)
```

| Test group | Assertions |
|---|---|
| Unit | schema drift, window boundaries, noise, theme cap, top-3 tie-break, fee threshold, each validator |
| Safety | reject zero writes; invalid token blocked; no send/overwrite/delete capability; `auto_send=False` |
| Integration | full run → approve → 1 doc record + 1 draft; six exact keys; subject prefix |
| Fidelity | quotes byte-equal to CSV; `source_url` matches row |
| Reproducibility | two runs same seed ⇒ identical `insights.json` snapshot |
| Limits | 250 / 6 / 5 / 3 / 2 thresholds |

CI rule: `pytest -q` must pass; `test_no_send_capability` and reject-path tests are **gating**.

### Exit Checklist — Phase 9
- [ ] `pytest -q` green
- [ ] Deliberately adding `email.send` to the registry makes CI fail
- [ ] Reject-path test proves byte-identical stores

---

## Phase 10 — Deliverables, README, and Demo

**Objective:** Produce everything in PRD §10 from the run artifacts.

### Steps

1. Export deliverables (copy, never regenerate by hand):
   ```powershell
   Copy-Item artifacts\runs\<run-id>\pulse.md deliverables\weekly_pulse.md
   ```
   - `deliverables/notes_doc_snippet.md` — render the last line of `store/notes.jsonl` as a fenced JSON block.
   - `deliverables/email_draft.txt` — render last line of `store/drafts.jsonl` as `Subject:` / `Body:`.
   - `deliverables/source_list.md` — the 4–6 verified URLs from `link_checks.json` + config.
2. Write `README.md` with the three mandatory sections:
   - **How to run**: venv, `pip install -r requirements.txt`, the two commands from Phase 8, output paths.
   - **Where MCP approval happens**: after `preview.vN.json` is written; CLI `Approve / Reject / Edit then approve`; no token ⇒ no tool call; only `notes.append_entry` and `email.create_draft` exist.
   - **What fee issue was identified from reviews**: the detected key (expected `brokerage`), `evidence_count`, example quote IDs, and the misunderstanding sentence; note the dataset figures 362 fee mentions / 172 brokerage mentions.
3. Record or link the ≤3-minute demo:
   | Time | Action |
   |---|---|
   | 0:00–0:25 | Show CSV (schema, date range) and PRD goal |
   | 0:25–0:55 | Run pipeline; show `insights.json` themes + top 3 + 3 quotes + fee issue |
   | 0:55–1:30 | Show pulse (word count) and explainer (bullets, 2 links, Last checked) |
   | 1:30–1:55 | **Reject** once — show audit event and unchanged stores |
   | 1:55–2:30 | **Approve** — show doc entry + draft, no send |
   | 2:30–3:00 | Show deliverables and README |

### Exit Checklist — Phase 10
- [ ] All PRD §10 deliverables exist and are generated from a real run
- [ ] README contains the three required sections
- [ ] Demo ≤3 minutes includes both reject and approve paths
- [ ] `architecture.md` §17 Definition of Done is satisfied end-to-end

---

## 3. Cross-Phase Runbook

```powershell
# Setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest

# Happy path
python -m src.pipeline --config config.yaml --csv groww_reviews.csv
python -m src.ui.cli --run-id run_20261221_001      # choose Approve

# Reject path (safety demo)
python -m src.ui.cli --run-id run_20261221_002      # choose Reject
Get-Content store\audit.jsonl -Tail 5

# Verify no send happened
Get-Content store\drafts.jsonl | Select-String '"status": "draft"'
pytest -q
```

**Failure playbook**

| Symptom | Check |
|---|---|
| `SchemaError` | CSV header vs `REQUIRED` set; BOM handled by `utf-8-sig` |
| Theme count 6+ | `max_themes` config and KMeans `k = min(max_themes, …)` |
| Quote mismatch | Ensure `Quote.text = r.review_text`, not normalized text |
| `pulse > 250 words` | `count_words` exclusions; trim narrative, keep quotes/actions |
| `needs_source_verification` | `link_checks.json` status codes; prefer reachable official sources |
| `GateDenied: not awaiting approval` | State machine was advanced (reject keeps AWAITING; approve sets COMMITTING) |
| Partial commit | `audit.jsonl` shows which capability failed; retry once with same token (IMP-08) |

---

## 4. Traceability: Implementation → Architecture → PRD

| Phase | Architecture components | PRD requirements |
|---|---|---|
| 0 | §7.3 types, §9 config, §7.1 LLM wrapper | NFR-5, FR-1.2 |
| 1 | C1–C2 | FR-1.1, FR-1.2, §4.3 |
| 2 | C3–C5 | FR-1.3–FR-1.9, NFR-2, NFR-3 |
| 3 | C6a–C6b | FR-2.1–FR-2.7, FR-3.1–FR-3.7 |
| 4 | C7 (§10 validators) | NFR-1–NFR-3, NFR-7 |
| 5 | C8/A9, §8 storage | FR-4.1, NFR-4, NFR-5, NFR-9 |
| 6 | C9 (§6 gateway/audit) | FR-4.2, FR-4.3, FR-4.7, FR-4.8 |
| 7 | C10–C12 (§6.3 registry) | FR-4.4, FR-4.5, FR-4.6 |
| 8 | C8 UI + `pipeline.py` | FR-4.1, FR-4.2, NFR-6 |
| 9 | §13 testing | All gating safety rules |
| 10 | PRD §10 deliverables | Demo, pulse, doc snippet, draft, CSV, sources, README |

---

## 5. Definition of Done (Implementation View)

- [ ] All ten phases' exit checklists pass.
- [ ] One real run over `groww_reviews.csv` yields `insights.json` with ≤5 themes, top 3, 3 verbatim quotes, and one review-derived fee issue (expected brokerage).
- [ ] `pulse.md` ≤250 words with four sections; `explainer.md` ≤6 bullets, neutral, 2 verified official links, `Last checked:`.
- [ ] Preview shown; reject path makes zero writes; approve path executes exactly `notes.append_entry` + `email.create_draft` with `auto_send=false`.
- [ ] `email.send` is absent from the registry; `pytest -q` green with gating safety tests.
- [ ] PRD §10 deliverables and README (run / approval / fee issue) are present, and the demo is ≤3 minutes.

---

## Appendix A — Full `config.yaml`

```yaml
window_weeks: 12
max_themes: 5
top_n: 3
quote_count: 3
min_fee_evidence: 10
max_pulse_words: 250
max_explainer_bullets: 6
source_links_count: 2
seed: 42
llm:
  mode: local                 # local | hosted
  model: "deterministic-local-v1"
  temperature: 0.0
  prompt_versions:
    clustering: "v1"
    clustering_label: "v1"
    pulse: "v1"
    explainer: "v1"
    fee_classify: "v1"
official_sources:
  - https://groww.in/pricing
  - https://groww.in/help
  - https://groww.in/help/mutual-funds
  - https://www.sebi.gov.in/
  - https://www.nseindia.com/
  - https://www.bseindia.com/
fee_source_preference:
  brokerage:
    - https://groww.in/pricing
    - https://www.sebi.gov.in/
  amc:
    - https://groww.in/help
    - https://www.sebi.gov.in/
  exit_load:
    - https://groww.in/help/mutual-funds
    - https://www.sebi.gov.in/
fee_fact_library:              # human-verified, facts-only; refresh verified_on monthly
  brokerage:
    verified_on: "2026-12-21"
    bullets:
      - "Brokerage is the fee charged by the broker for executing an order."
      - "For equity delivery and intraday orders, Groww lists a per-order brokerage in its published pricing schedule."
      - "Brokerage may be applied on both the buy and the sell leg of a trade; check the order-level charge breakdown."
      - "Statutory levies such as GST, STT and exchange/DP charges are separate from brokerage and appear in the transaction summary."
      - "Users frequently report confusion because Groww advertises no annual maintenance charge, which is different from per-order brokerage."
      - "If a deduction looks unexpected, review the order-wise charges in the app and verify against the official pricing page."
approval:
  token_ttl_seconds: 300
  require_identity: true
```

> The brokerage bullets above are a starting template only — confirm every figure against the official pages during Phase 3 source verification before shipping. Never state a rupee amount that has not been verified.

## Appendix B — File Checklist

```
config.yaml · requirements.txt · README.md
src/__init__.py · src/models.py · src/llm.py · src/pipeline.py
src/ingest.py · src/normalize.py · src/clustering.py · src/ranking.py
src/quotes.py · src/fee_detector.py · src/pulse.py · src/explainer.py
src/validators.py · src/artifacts.py · src/mcp_schemas.py · src/gateway.py · src/orchestrator.py
src/adapters/__init__.py · src/adapters/base.py · src/adapters/notes.py
src/adapters/email.py · src/adapters/audit.py
src/ui/__init__.py · src/ui/preview.py · src/ui/cli.py
src/prompts/clustering_label.v1.txt · src/prompts/fee_classify.v1.txt
src/prompts/pulse.v1.txt · src/prompts/explainer.v1.txt
tests/test_validators.py · tests/test_gateway.py · tests/test_no_send_capability.py
tests/test_integration.py · tests/test_fidelity.py
artifacts/runs/<run_id>/* · store/{notes,drafts,audit}.jsonl
deliverables/{weekly_pulse.md,notes_doc_snippet.md,email_draft.txt,source_list.md}
```
