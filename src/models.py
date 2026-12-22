"""Core domain types shared across phases.

Phase 1 uses ``Review`` only; the remaining types are defined here so later
phases can import them without changing the data contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class Review:
    """A single public app-store review.

    ``review_text`` is the RAW cell from the CSV and must never be modified.
    ``normalized_text`` is derived for clustering/keyword matching only.
    """

    review_id: str
    source: str
    date: str
    rating: int
    review_text: str
    source_url: str
    normalized_text: str = ""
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
    negative_count: int = 0  # internal ranking signal; not in doc payload
    keywords: str = ""  # top TF-IDF terms; audit only, not in doc payload


@dataclass(frozen=True)
class Quote:
    review_id: str
    source: str
    date: str
    rating: int
    text: str  # copied from Review.review_text by ID (ADR-03)
    source_url: str
    theme: str


@dataclass
class FeeIssue:
    key: str  # internal fact-library key, e.g. "brokerage"
    name: str
    misunderstanding: str
    evidence_count: int
    example_quote_ids: list[str] = field(default_factory=list)
    theme_id: str | None = None  # theme that best carries the fee confusion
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
