"""Phase 2 — Step 1: bounded theme clustering (FR-1.3, FR-1.4).

TF-IDF + KMeans groups substantive reviews into at most ``max_themes`` clusters;
the versioned LLM prompts provide human-readable labels. Raw review text is
never modified — frozen ``Review`` objects are rebuilt with ``theme_id`` set.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from .models import Review, Theme
from .utils import parse_json_safe

# Generic English + Hinglish filler tokens would otherwise dominate TF-IDF and
# collapse every cluster into the same "app" label.
STOP_WORDS = sorted(
    ENGLISH_STOP_WORDS.union(
        {
            "app", "hai", "bahut", "se", "ke", "hi", "ka", "ki", "to", "bhi",
            "mat", "kar", "na", "ye", "woh", "mein", "aur", "sab", "kuch",
        }
    )
)


def _members_indices(labels, cid: int) -> list[int]:
    return [i for i, label in enumerate(labels) if int(label) == cid]


def cluster(
    rows: list[Review], max_themes: int, seed: int, llm
) -> tuple[list[Theme], list[Review]]:
    """Return (themes, rows_with_theme_ids).

    Every substantive row gets a theme id; noise rows are explicitly labelled
    ``noise`` so they are never ranked or quoted.
    """
    docs = [r for r in rows if not r.is_noise]
    if len(docs) < max_themes * 3:
        raise ValueError("Not enough substantive reviews to cluster")

    vec = TfidfVectorizer(
        ngram_range=(1, 2),
        min_df=3,
        max_features=20000,
        sublinear_tf=True,
        stop_words=STOP_WORDS,
    )
    X = vec.fit_transform([r.normalized_text for r in docs])
    terms = vec.get_feature_names_out()
    if X.shape[1] < 2:
        raise ValueError("Vocabulary too small for clustering")

    # ADR-08: k is bounded by max_themes from the very start.
    k = min(max_themes, max(2, len(docs) // 100), len(docs))
    model = KMeans(n_clusters=k, random_state=seed, n_init=10).fit(X)
    labels = model.labels_

    themes: list[Theme] = []
    labeled_by_id: dict[str, Review] = {}
    for cid in sorted({int(x) for x in labels}):
        idx = _members_indices(labels, cid)
        scores = np.asarray(X[idx].sum(axis=0)).ravel()
        top_idx = scores.argsort()[-6:][::-1]
        top_terms = ", ".join(str(terms[i]) for i in top_idx)
        samples = " | ".join(docs[i].review_text[:180] for i in idx[:5])

        fallback = {
            "theme_name": f"{top_terms.split(',')[0].strip().title()} feedback",
            "description": "Recurring review cluster.",
            "sentiment": "mixed",
        }
        raw = llm.complete("clustering_label", {"top_terms": top_terms, "samples": samples})
        label = parse_json_safe(raw, fallback)
        theme_name = str(label.get("theme_name") or fallback["theme_name"])[:80]
        description = str(label.get("description") or fallback["description"])[:200]
        sentiment = str(label.get("sentiment") or "mixed").lower()
        if sentiment not in {"positive", "negative", "mixed"}:
            sentiment = "mixed"

        n = len(idx)
        avg = sum(docs[i].rating for i in idx) / n
        theme_id = f"t{cid}"
        themes.append(
            Theme(
                theme_id=theme_id,
                theme_name=theme_name,
                review_count=n,
                share_pct=round(100 * n / len(docs), 2),
                avg_rating=round(avg, 2),
                sentiment=sentiment,  # type: ignore[arg-type]
                description=description,
                negative_count=sum(docs[i].rating <= 2 for i in idx),
                keywords=top_terms,
            )
        )
        for i in idx:
            r = docs[i]
            labeled_by_id[r.review_id] = replace(r, theme_id=theme_id)

    if len(themes) > max_themes:
        raise ValueError("Theme count exceeded max_themes")

    labeled_rows = [
        labeled_by_id.get(r.review_id, replace(r, theme_id="noise")) for r in rows
    ]
    return sorted(themes, key=lambda t: t.theme_id), labeled_rows
