"""Checks the panel's safeguards. Run: python -m unittest discover -s tests"""
import datetime as dt
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import panel  # noqa: E402


class Panel(unittest.TestCase):
    def test_a_missing_or_impossible_score_blocks_publishing(self):
        good = {"AAA": {"score": 3, "verdict": "Balanced."}}
        self.assertEqual(panel.check([good], {"AAA": "Balanced."}, ["AAA"]), [])
        self.assertTrue(panel.check([{"AAA": {"score": 7, "verdict": "x"}}], {"AAA": "x"}, ["AAA"]))
        self.assertTrue(panel.check([{}], {"AAA": "x"}, ["AAA"]))
        self.assertTrue(panel.check([good], {}, ["AAA"]))

    def test_year_to_date_total_beats_the_single_quarter(self):
        def f(start, val):
            return {"start": start, "end": "2026-09-30", "val": val, "filed": "2026-11-01"}
        gaap = {"NetIncomeLoss": {"units": {"USD": [f("2026-07-01", 1), f("2026-01-01", 9)]}}}
        self.assertEqual(panel.near(gaap, ["NetIncomeLoss"], dt.date(2026, 9, 30))["value"], 9)
        self.assertIsNone(panel.near(gaap, ["NetIncomeLoss"], dt.date(2025, 9, 30)))

    def test_published_file_has_every_judge_for_every_company(self):
        d = json.loads((ROOT / "site/data/panel.json").read_text())
        for t, c in d["companies"].items():
            self.assertEqual({len(c["scores"]), len(c["said"])}, {len(d["judges"])}, t)


if __name__ == "__main__":
    unittest.main()
