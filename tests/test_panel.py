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

    def test_record_keeps_every_company_and_allows_for_splits(self):
        first = panel.log([], "2027-01-05", {"AAA": 4.0, "BBB": 2.0}, {}, ["AAA"], {"asOf": "2027-01-04", "fund": 700, "prices": {"AAA": 100, "BBB": 10}})
        later = {"asOf": "2027-01-20", "fund": 710, "prices": {"AAA": 55, "CCC": 7}, "splits": {"AAA": 2}}
        with self.assertRaisesRegex(ValueError, "BBB"):  # it left the list, but it still counts
            panel.log(first, "2027-01-21", {"AAA": 4.0, "CCC": 3.0}, {}, ["AAA"], later)
        r = panel.log(first, "2027-01-21", {"AAA": 4.0, "CCC": 3.0}, {}, ["AAA"], {**later, "gone": ["BBB"]})
        self.assertEqual(r[0]["prices"], {"AAA": 50, "BBB": 10})
        self.assertEqual(r[1]["prices"], {"AAA": 55, "BBB": 10, "CCC": 7})
        self.assertEqual(len(panel.log(r, "2027-01-21", {"AAA": 4.0}, {}, [], {"asOf": "2027-01-20", "fund": 710, "prices": {"AAA": 55, "BBB": 9}})), 2)

    def test_record_needs_the_fund_price(self):
        with self.assertRaisesRegex(ValueError, "fund"):
            panel.log([], "2027-01-05", {"AAA": 4.0}, {}, [], {"asOf": "2027-01-04", "prices": {"AAA": 1}})

    def test_brief_gives_the_right_number_of_judges(self):
        d = json.loads((ROOT / "config/judges.json").read_text())
        self.assertIn(f"one of {['five', 'six', 'seven', 'eight', 'nine'][len(d['judges']) - 5]} independent judges", d["brief"][0])
        self.assertTrue(all(j["name"] and j["asks"] and j["outlook"] for j in d["judges"]))

    def test_published_file_has_every_judge_for_every_company(self):
        d = json.loads((ROOT / "site/data/panel.json").read_text())
        for t, c in d["companies"].items():
            self.assertEqual({len(c["scores"]), len(c["said"])}, {len(d["judges"])}, t)


if __name__ == "__main__":
    unittest.main()
