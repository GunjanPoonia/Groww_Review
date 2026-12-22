"""Phase 1 exit-criteria tests (stdlib unittest; also discoverable by pytest)."""
from __future__ import annotations

import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from src.ingest import SchemaError, load_and_validate
from src.normalize import is_noise, window_and_normalize
from src.phase1 import run_phase1, write_artifacts

ROOT = Path(__file__).resolve().parents[1]
HEADER = ["review_id", "source", "date", "rating", "review_text", "source_url"]


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


class Phase1IngestTests(unittest.TestCase):
    def test_schema_error_names_missing_and_extra_columns(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.csv"
            write_csv(p, HEADER[:-1] + ["unexpected"], [["x", "Google Play", "2026-12-20", "5", "good review text here"]])
            with self.assertRaises(SchemaError) as ctx:
                load_and_validate(str(p))
            msg = str(ctx.exception)
            self.assertIn("source_url", msg)
            self.assertIn("unexpected", msg)

    def test_raw_text_is_byte_for_byte_preserved(self):
        tricky = ' charges bahut hai, but "AMC" nahi ❤️❤️ — ok?  https://x.in/review '
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "tricky.csv"
            write_csv(p, HEADER, [["gp_1", "Google Play", "2026-12-20", "5", tricky, "https://x.in/1"]])
            rows, stats = load_and_validate(str(p))
        self.assertEqual(stats["valid"], 1)
        self.assertEqual(rows[0].review_text, tricky)
        self.assertEqual(rows[0].rating, 5)

    def test_duplicates_and_invalid_rows_are_counted(self):
        rows_data = [
            ["gp_1", "Google Play", "2026-12-20", "5", "a valid substantive review text", "u1"],
            ["gp_1", "Google Play", "2026-12-20", "5", "duplicate id should be dropped", "u1"],
            ["gp_2", "Google Play", "2026-12-20", "5", "   ", "u2"],
            ["gp_3", "Google Play", "not-a-date", "5", "bad date row", "u3"],
            ["gp_4", "Google Play", "2026-12-20", "6", "bad rating row", "u4"],
            ["gp_5", "Apple App Store", "2026-12-19", "4", "another valid substantive review text", "u5"],
        ]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "mixed.csv"
            write_csv(p, HEADER, rows_data)
            rows, stats = load_and_validate(str(p))
        self.assertEqual([r.review_id for r in rows], ["gp_1", "gp_5"])
        self.assertEqual(stats["read"], 6)
        self.assertEqual(stats["deduped"], 1)
        self.assertEqual(stats["empty_text"], 1)
        self.assertEqual(stats["bad_date"], 1)
        self.assertEqual(stats["bad_rating"], 1)
        self.assertEqual(stats["valid"], 2)


class Phase1NormalizeTests(unittest.TestCase):
    def test_noise_detection(self):
        for short in ("good", "👍", "❤️❤️", "help me", "https://x.in/only-link"):
            self.assertTrue(is_noise(short), short)
        self.assertFalse(is_noise("simple app but brokerage charges feel high on intraday trades"))
        self.assertFalse(is_noise("बहुत अच्छा ऐप है, कोई annual maintenance charge नहीं"))

    def test_window_edges_are_inclusive_and_weeks_bounded(self):
        rows = [
            ReviewLike("r_start", "2026-10-25"),  # exactly 8 weeks before today
            ReviewLike("r_end", "2026-12-20"),
            ReviewLike("r_old", "2026-10-24"),
            ReviewLike("r_future", "2026-12-21"),
        ]
        kept, info = window_and_normalize(rows, 8, date(2026, 12, 20))
        self.assertEqual([r.review_id for r in kept], ["r_start", "r_end"])
        self.assertEqual(info["window_start"], "2026-10-25")
        self.assertEqual(info["window_end"], "2026-12-20")
        with self.assertRaises(ValueError):
            window_and_normalize(rows, 13, date(2026, 12, 20))

    def test_normalized_text_is_derived_without_mutating_raw(self):
        raw = "  Great APP ❤️❤️  https://x.in/r  but   charges high  "
        r = ReviewLike("r1", "2026-12-20", text=raw)
        kept, _ = window_and_normalize([r], 12, date(2026, 12, 20))
        out = kept[0]
        self.assertEqual(out.review_text, raw)
        self.assertNotIn("https", out.normalized_text)
        self.assertNotIn("❤", out.normalized_text)
        self.assertEqual(out.normalized_text, "great app but charges high")
        self.assertFalse(out.is_noise)


class Phase1RealDataTests(unittest.TestCase):
    def test_full_csv_phase1_run_is_verifiable_and_write_free(self):
        store = ROOT / "store"
        before = sorted(p.name for p in store.iterdir()) if store.exists() else []
        rows, window, stats = run_phase1(ROOT / "groww_reviews.csv", ROOT / "config.yaml")
        after = sorted(p.name for p in store.iterdir()) if store.exists() else []

        self.assertEqual(before, after, "Phase 1 must not write to store/")
        self.assertEqual(stats["anchor_date"], "2026-12-20")
        self.assertEqual(window["window_start"], "2026-09-27")  # today − 12 weeks
        self.assertEqual(window["observed_start"], "2026-09-28")  # first review in data
        self.assertEqual(window["total_reviews"], 10606)
        self.assertGreater(window["substantive_reviews"], 0)
        self.assertGreater(window["noise_reviews"], 0)
        self.assertEqual(
            window["substantive_reviews"] + window["noise_reviews"], window["total_reviews"]
        )
        self.assertTrue(all(r.review_text.strip() for r in rows))

    def test_write_artifacts_stays_under_artifacts_dir(self):
        with tempfile.TemporaryDirectory() as td:
            out = write_artifacts([], {"window_start": "x"}, {"anchor_date": "x"}, Path(td) / "artifacts")
            self.assertTrue((out / "cleaned_reviews.jsonl").exists())
            self.assertTrue((out / "summary.json").exists())
            self.assertFalse((Path(td) / "store").exists())


def ReviewLike(review_id: str, day: str, text: str = "brokerage charges are high on intraday orders"):
    """Small helper producing a Review without importing test-only CSV plumbing."""
    from src.models import Review

    return Review(
        review_id=review_id,
        source="Google Play",
        date=day,
        rating=3,
        review_text=text,
        source_url=f"https://x.in/{review_id}",
    )


if __name__ == "__main__":
    unittest.main()
