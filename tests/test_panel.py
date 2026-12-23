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

    def test_nothing_goes_live_without_the_manager(self):
        notes, verdicts = {"AAA": {"read": "It sells tea.", "for": [{"text": "Sales rose."}], "against": ["It owes money."]}}, {"AAA": "Balanced."}
        judges = [{"AAA": {"score": 3, "verdict": "Fair."}}, {"AAA": {"score": 4, "verdict": "Good."}}]
        ok = {"AAA": {"cleared": True, "checked": panel.code("Balanced.", notes["AAA"], [j["AAA"] for j in judges])}}
        self.assertEqual(panel.uncleared(ok, verdicts, notes, judges), [])
        self.assertIn("isn't cleared", panel.uncleared({}, verdicts, notes, judges)[0])
        self.assertIn("isn't cleared", panel.uncleared({"AAA": {**ok["AAA"], "cleared": False}}, verdicts, notes, judges)[0])
        # A clearance covers only the text and scores the manager saw.
        self.assertIn("changed", panel.uncleared(ok, {"AAA": "Superb."}, notes, judges)[0])
        self.assertIn("changed", panel.uncleared(ok, verdicts, {"AAA": {**notes["AAA"], "against": []}}, judges)[0])
        self.assertIn("changed", panel.uncleared(ok, verdicts, notes, [judges[0], {"AAA": {"score": 3, "verdict": "Good."}}])[0])
        self.assertIn("changed", panel.uncleared(ok, verdicts, notes, [judges[0], {"AAA": {"score": 4, "verdict": "Superb."}}])[0])
        linked = {"AAA": {**notes["AAA"], "for": [{"text": "Sales rose.", "source": "https://example.com"}]}}
        self.assertIn("changed", panel.uncleared(ok, verdicts, linked, judges)[0])
        self.assertIn("changed", panel.uncleared({"AAA": {"cleared": True}}, verdicts, notes, judges)[0])

    def test_the_manager_explains_wide_disagreement(self):
        notes, verdicts = {"AAA": {"read": "It sells tea.", "for": [], "against": []}}, {"AAA": "Balanced."}
        judges = [{"AAA": {"score": 2, "verdict": "Weak."}}, {"AAA": {"score": 4, "verdict": "Good."}}]
        ok = {"cleared": True, "checked": panel.code("Balanced.", notes["AAA"], [j["AAA"] for j in judges])}
        self.assertIn("disagree", panel.uncleared({"AAA": ok}, verdicts, notes, judges)[0])
        self.assertEqual(panel.uncleared({"AAA": {**ok, "split": "Price against growth."}}, verdicts, notes, judges), [])

    def test_figures_missing_from_the_filings_are_pointed_out(self):
        known = panel.numbers({"a": 340_500_000, "b": [["2026-09-30", 64.0]], "c": None, "d": {"e": -2_600_000_000}, "f": True})
        self.assertEqual(panel.unmatched("Sales rose 64% to $340.5M, and it owes $2.6B.", known), [])
        self.assertEqual(panel.unmatched("Profit was $126.8M, up 12.5%, on $1,200 a day.", known), ["$126.8M", "12.5%", "$1,200"])

    def test_brief_gives_the_right_number_of_judges(self):
        d = json.loads((ROOT / "config/judges.json").read_text())
        self.assertIn(f"one of {['five', 'six', 'seven', 'eight', 'nine'][len(d['judges']) - 5]} independent judges", d["brief"][0])
        self.assertTrue(all(j["name"] and j["asks"] and j["outlook"] for j in d["judges"]))
        self.assertIn("don't score", d["manager"]["brief"][0])

    def test_published_file_has_every_judge_for_every_company(self):
        d = json.loads((ROOT / "site/data/panel.json").read_text())
        for t, c in d["companies"].items():
            self.assertEqual({len(c["scores"]), len(c["said"])}, {len(d["judges"])}, t)


if __name__ == "__main__":
    unittest.main()
