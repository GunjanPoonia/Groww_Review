"""Phase 2 exit-criteria tests (stdlib unittest; also discoverable by pytest)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.clustering import cluster
from src.fee_detector import detect_fee_issue, tally_fee_patterns
from src.ingest import load_and_validate
from src.llm import LLMClient
from src.models import FeeIssue, Review, Theme
from src.phase1 import load_config, run_phase1
from src.phase2 import build_insights, run_phase2
from src.quotes import select_quotes
from src.ranking import top_themes

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.yaml")


def make_review(rid: str, text: str, rating: int = 3, theme_id: str | None = None,
                noise: bool = False) -> Review:
    return Review(
        review_id=rid,
        source="Google Play",
        date="2026-12-20",
        rating=rating,
        review_text=text,
        source_url=f"https://x.in/{rid}",
        normalized_text=" ".join(text.lower().split()),
        is_noise=noise,
        theme_id=theme_id,
    )


class Phase2ClusteringTests(unittest.TestCase):
    def test_clusters_are_bounded_and_every_row_is_labelled(self):
        groups = [
            "brokerage charges are high on every intraday order",
            "customer support is slow and unhelpful when I complain",
            "the app interface design is clean and features are useful",
            "redemption and withdrawal of money is delayed",
        ]
        rows = [
            make_review(f"r{i}_{j}", text, rating=2 if i % 2 else 4)
            for i, text in enumerate(groups)
            for j in range(5)
        ]
        rows.append(make_review("noise", "good", noise=True))
        themes, labeled = cluster(rows, 5, 42, LLMClient(CFG))

        self.assertLessEqual(len(themes), 5)
        self.assertGreaterEqual(len(themes), 2)
        self.assertEqual(len(labeled), len(rows))
        self.assertTrue(all(r.theme_id and r.theme_id.startswith("t") for r in labeled if not r.is_noise))
        self.assertTrue(all(r.theme_id == "noise" for r in labeled if r.is_noise))
        self.assertTrue(all(t.theme_name and 0 <= t.share_pct <= 100 for t in themes))
        self.assertEqual(sum(t.review_count for t in themes), len(rows) - 1)
        self.assertTrue(all(r.review_text == next(x.review_text for x in rows if x.review_id == r.review_id)
                            for r in labeled))

    def test_not_enough_substantive_rows_raises(self):
        rows = [make_review(f"r{i}", "short review text here") for i in range(5)]
        with self.assertRaises(ValueError):
            cluster(rows, 5, 42, LLMClient(CFG))


class Phase2RankingQuoteTests(unittest.TestCase):
    def test_top_themes_sorted_by_negative_then_volume(self):
        themes = [
            Theme("t0", "Low", 100, 10.0, 3.0, "mixed", "d", negative_count=1),
            Theme("t1", "High", 50, 5.0, 2.0, "negative", "d", negative_count=9),
            Theme("t2", "TieBig", 60, 6.0, 3.0, "mixed", "d", negative_count=4),
            Theme("t3", "TieSmall", 20, 2.0, 3.0, "mixed", "d", negative_count=4),
        ]
        result = top_themes(themes, 3)
        self.assertEqual([t.theme_name for t in result], ["High", "TieBig", "TieSmall"])

    def test_quotes_are_three_and_verbatim(self):
        rows = [
            make_review("a", "brokerage charges are high on intraday orders", 2, "t0"),
            make_review("b", "support team never replied to my complaint", 1, "t1"),
            make_review("c", "the interface and charts are excellent for beginners", 5, "t2"),
        ]
        top3 = [
            Theme("t0", "Fees", 1, 33.3, 2.0, "negative", "d"),
            Theme("t1", "Support", 1, 33.3, 1.0, "negative", "d"),
            Theme("t2", "UX", 1, 33.3, 5.0, "positive", "d"),
        ]
        fee = FeeIssue("brokerage", "Brokerage", "confusion", 3, ["a"], theme_id="t0")
        quotes = select_quotes(rows, top3, fee, 3)
        raw = {r.review_id: r.review_text for r in rows}
        self.assertEqual(len(quotes), 3)
        self.assertEqual({q.theme for q in quotes}, {"Fees", "Support", "UX"})
        for q in quotes:
            self.assertEqual(q.text, raw[q.review_id])
            self.assertEqual(q.source_url, f"https://x.in/{q.review_id}")


class Phase2RealDataTests(unittest.TestCase):
    def test_fee_issue_is_review_derived_and_insights_complete(self):
        run_id, insights, details, path = run_phase2(
            ROOT / "groww_reviews.csv", ROOT / "config.yaml"
        )
        fee = insights["fee_issue"]
        self.assertEqual(len(insights["themes"]) <= 5, True)
        self.assertEqual(len(insights["top_3"]), 3)
        self.assertEqual(len(insights["quotes"]), 3)
        self.assertEqual(fee["status"], "detected")
        self.assertEqual(fee["key"], "brokerage")
        self.assertGreaterEqual(fee["evidence_count"], 10)
        self.assertGreater(insights["fee_tallies"]["brokerage"], insights["fee_tallies"]["exit_load"])
        self.assertTrue(fee["example_quote_ids"])
        ids = {r.review_id for r in details["labeled_rows"]}
        self.assertTrue(all(i in ids for i in fee["example_quote_ids"]))

        window = insights["window"]
        for key in ("window_start", "window_end", "observed_start", "observed_end"):
            self.assertIn(key, window)

        raw_rows, _ = load_and_validate(str(ROOT / "groww_reviews.csv"))
        raw_text = {r.review_id: r.review_text for r in raw_rows}
        for q in insights["quotes"]:
            self.assertEqual(q["text"], raw_text[q["review_id"]])
        self.assertTrue(path.exists())
        self.assertTrue(path.read_text(encoding="utf-8").startswith("{"))

    def test_determinism_same_seed_produces_same_insights(self):
        rows, window, _ = run_phase1(ROOT / "groww_reviews.csv", ROOT / "config.yaml")
        first, _ = build_insights(CFG, rows, window, "run_det")
        second, _ = build_insights(CFG, rows, window, "run_det")
        for key in ("themes", "top_3", "quotes", "fee_issue"):
            self.assertEqual(first[key], second[key], key)

    def test_phase2_does_not_write_to_store(self):
        store = ROOT / "store"
        before = sorted(p.name for p in store.iterdir()) if store.exists() else []
        run_phase2(ROOT / "groww_reviews.csv", ROOT / "config.yaml")
        after = sorted(p.name for p in store.iterdir()) if store.exists() else []
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
