"""Checks the panel's safeguards. Run: python -m unittest discover -s tests"""
import contextlib
import datetime as dt
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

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

    def test_scores_given_between_reviews_stay_out_of_the_results(self):
        record = {"rounds": [{"judged": "2027-01-05", "scores": {"AAA": 4.0, "BBB": 2.0}}], "rescored": [{"judged": "2027-01-09", "scores": {"BBB": 1.6}}]}
        self.assertEqual(panel.scores_before(record, "2027-01-20"), {"AAA": 4.0, "BBB": 1.6})  # the next review compares with the latest
        self.assertEqual(panel.scores_before(record, "2027-01-09"), {"AAA": 4.0, "BBB": 2.0})
        with tempfile.TemporaryDirectory() as d, mock.patch.object(panel, "RECORD", pathlib.Path(d) / "record.json"):
            panel.save_record(record)
            self.assertEqual(panel.track_record(), record)

    def test_only_the_named_companies_can_get_new_scores(self):
        case = lambda scores, was: {"filed": {"quarterEnd": "2026-09-30"}, "verdict": "New." if was else "Old.", "scores": scores, "said": [[s, "x"] for s in scores],
                                    "average": scores[0], "was": was, "why": "It sold shares." if was else None, "code": "c"}
        old = {"quarterEnd": "2026-09-30", "verdict": "Old.", "scores": [3, 3], "said": ["x", "x"], "split": None, "was": None, "why": None, "note": None}
        cases = {"AAA": case([2, 2], 3.0), "BBB": case([3, 3], None)}
        group = {"wrong": [], "said": [], "code": "g"}
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "site/data").mkdir(parents=True)
            path = root / "site/data/panel.json"
            path.write_text(json.dumps({"judged": "2026-12-23", "advisors": [], "companies": {"AAA": old, "BBB": old}}))
            (root / "manager.json").write_text(json.dumps({"AAA": {"cleared": True, "checked": "c"}, panel.ADVISORS: {"cleared": True, "checked": "g"}}))
            with mock.patch.multiple(panel, ROOT=root, RECORD=root / "record.json", gather=lambda f: ([], [], cases), advice=lambda f, c: group), \
                    mock.patch.multiple(panel.u, site_file=lambda n: {}, mark_unchecked=lambda: []), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "AAA: the scores"):
                    panel.correct(root)
                with self.assertRaisesRegex(SystemExit, "BBB isn't cleared"):
                    panel.correct(root, ["AAA", "BBB"])
                panel.correct(root, ["AAA"])
                now = json.loads(path.read_text())
                self.assertEqual((now["judged"], now["companies"]["BBB"]), ("2026-12-23", old))
                self.assertEqual([now["companies"]["AAA"][k] for k in ("scores", "was", "why", "judged")], [[2, 2], 3.0, "It sold shares.", panel.today()])
                self.assertEqual(panel.track_record(), {"rounds": [], "rescored": [{"judged": panel.today(), "scores": {"AAA": 2}}]})
                cases["BBB"] = case([1, 1], 3.0)
                (root / "manager.json").write_text(json.dumps({t: {"cleared": True, "checked": "g" if t == panel.ADVISORS else "c"} for t in ("AAA", "BBB", panel.ADVISORS)}))
                panel.correct(root, ["BBB"])  # a second time on the same day keeps the first
                self.assertEqual(panel.track_record()["rescored"], [{"judged": panel.today(), "scores": {"AAA": 2, "BBB": 1}}])

    def test_record_needs_the_fund_price(self):
        with self.assertRaisesRegex(ValueError, "fund"):
            panel.log([], "2027-01-05", {"AAA": 4.0}, {}, [], {"asOf": "2027-01-04", "prices": {"AAA": 1}})

    EVIDENCE = {"salesByQuarter": [["2026-09-30", 100e6, 64.0]], "revenueTTM": 340_500_000, "growthTTM": 70.2, "quarterEnd": "2026-09-30",
                "scoreParts": {"growth": 40.0}, "siteCashAndDebtCheck": {"months": 12, "debt": 2.6e9}, "dilutedShares": {"now": 126.6e6},
                "yearToDate": {"netIncome": {"value": -30.3e6}}, "priceToSales12m": 6.0, "priceToLatestQuarterTimesFour": 5.1,
                "shownOnSite": {"for": ["Sales rose 64%."], "against": []}}
    NOTE = {"read": "It sells tea.", "for": [{"text": "Sales rose.", "source": "https://a.example", "also": "https://b.example"}], "against": ["It owes money."],
            "price": {"value": 10.0}, "marketCap": {"value": 2.043e9}, "target": {"value": 12.0, "note": "average", "source": "https://t.example"}}

    def case(self, note=None, evidence=None, scores=(3, 4), said=("Fair.", "Good."), verdict="Balanced.", before=None, why=None):
        judges = [{"AAA": {"score": s, "verdict": v}} for s, v in zip(scores, said)]
        notes = {} if note is False else {"AAA": note or self.NOTE}
        return panel.build({"AAA": {**self.EVIDENCE, **(evidence or {})}}, notes, {}, judges, {"AAA": verdict}, before or {}, why or {})

    RULES = [{"fact": "Shares are risky.", "source": "https://sec.example"}]
    LEVELS = {"economy": [{"fact": "Rates rose.", "source": "https://fed.example"}], "ownership": [{"company": "AAA", "fact": "The founder has the votes.", "source": "https://votes.example"}],
              "prices": {"AAA": {"average50": 8.0, "average200": 12.5, "low": 5.0, "high": 20.0, "asOf": "2026-12-20", "source": "https://range.example"}}}

    def together(self):
        note = {**self.NOTE, "price": {"value": 10.0, "asOf": "2026-12-22"}}
        cases = {"AAA": self.case(note=note)["AAA"], "BBB": self.case(note={**note, "read": "It sells chips to AI data centers."})["AAA"], "PICK": self.case()["AAA"]}
        for c in cases.values():
            c["filed"] = {**c["filed"], "name": "Tea Co", "industry": "Food", "operatingMargin": -5.0, "grossMargin": 40.0, "marginChange": 2.0,
                          "siteCashAndDebtCheck": {"flags": ["debt"], "fromOperations": 1e6}, "balance": {"unpaidCustomerBills": {"concept": "Bills", "value": 30}, "inventory": {"concept": "Stock", "value": 9}},
                          "yearAgo": {"unpaidCustomerBills": {"concept": "Bills", "value": 10}, "inventory": {"concept": "OtherStock", "value": 3}}}
        return panel.together(cases, ["PICK"], self.RULES, self.LEVELS, {"abroad": {"BBB": "Israel"}, "dividends": {"PICK": {"value": 5}, "AAA": {"value": 7}}})

    def test_advisors_count_only_the_ranked_companies(self):
        facts = self.together()
        self.assertEqual((facts["ranked"], facts["byIndustry"]), (2, {"Food": ["AAA", "BBB"]}))
        self.assertEqual(facts["notesMentionAIOrDataCenters"], {"count": 1, "companies": ["BBB"]})
        self.assertEqual((facts["cashOrDebtWarning"]["count"], facts["operationsUsedCashOver12Months"]["count"], facts["worthUnder10B"]["count"]), (2, 0, 2))
        self.assertEqual(facts["dividendsPaid"], {"AAA": {"value": 7}})

    def test_advisors_see_each_level(self):
        facts = self.together()
        price = facts["companies"]["AAA"]["sharePrice"]
        self.assertEqual([price[k] for k in ("fromHigh%", "aboveLow%", "from50DayAverage%", "from200DayAverage%")], [-50, 100, 25, -20])
        self.assertIsNone(facts["companies"]["BBB"]["sharePrice"])
        self.assertEqual((facts["halfOrMoreBelow12MonthHigh"]["companies"], facts["above200DayAverage"]["companies"]), (["AAA"], []))
        business = facts["companies"]["AAA"]["business"]
        self.assertEqual(business["unpaidCustomerBills"], {"now": 30, "yearAgo": 10, "change%": 200})
        self.assertIsNone(business["unsoldStock"])  # filed under another label a year ago, so the two can't be compared

    def test_an_old_share_price_range_has_to_be_looked_up_again(self):
        day = lambda ago: {"asOf": (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=ago)).isoformat()}
        self.assertEqual(panel.stale({"prices": {"NEW": day(5), "OLD": day(40)}}, ["NEW", "OLD", "NONE"]), ["OLD", "NONE"])

    def test_companies_set_up_abroad_are_named(self):
        r = lambda code, name: {"stateOfIncorporation": code, "stateOfIncorporationDescription": name}
        self.assertEqual(panel.set_up_abroad({"US": r("DE", "DE"), "NONE": r("", ""), "IL": r("L3", "Israel")}), {"IL": "Israel"})

    def test_a_company_with_several_kinds_of_share_is_spotted(self):
        cover = lambda *ends: {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": e, "val": 1} for e in ends]}}}}
        end = dt.date(2026, 9, 30)
        self.assertTrue(panel.one_kind(cover("2026-08-01", "2026-11-02"), end))
        self.assertFalse(panel.one_kind(cover("2023-03-29"), end))  # it had one kind until 2023
        self.assertFalse(panel.one_kind({}, end))

    def test_advisors_answers_are_complete_and_link_only_to_known_pages(self):
        facts = self.together()
        facts["companies"].update({t: {"sources": []} for t in ("CCC", "DDD")})
        name = lambda t, **more: {"company": t, "text": "It swings.", **more}
        good = {"view": "Shares can halve.", "ask": "Could you wait?", "points": [{"text": "They swing.", "source": "https://fed.example"}, {"text": "Some lose money."}],
                "strongest": [name("AAA", source="https://range.example"), name("BBB")], "weakest": [name("CCC"), name("DDD")], "challenge": name("AAA", source="https://a.example")}
        self.assertEqual(panel.check_advice([good], facts), [])
        for reason, bad in {
                "needs": {}, "needs a view": {**good, "ask": ""}, "two or three points": {**good, "points": good["points"][:1]}, "a challenge": {**good, "challenge": {}},
                "each side": {**good, "weakest": good["weakest"][:1]}, "isn't one of the ranked": {**good, "weakest": [name("CCC"), name("PICK")]},
                "both strongest and weakest": {**good, "weakest": [name("AAA"), name("DDD")]}, "isn't in the facts": {**good, "points": [*good["points"], {"text": "Look.", "source": "https://other.example"}]},
                "isn't in its facts": {**good, "strongest": [name("AAA"), name("BBB", source="https://range.example")]}, "limit for a view": {**good, "view": "word " * 26}}.items():
            with self.subTest(reason):
                self.assertIn(reason, " ".join(panel.check_advice([bad], facts)))

    def test_advisors_need_the_managers_clearance_too(self):
        group = {"_advisors": {"code": "abc"}}
        ok = {"cleared": True, "checked": "abc"}
        self.assertEqual(panel.uncleared({"_advisors": ok}, group, {}), [])
        self.assertTrue(panel.uncleared({}, group, {}))
        self.assertTrue(panel.uncleared({"_advisors": {**ok, "checked": "old"}}, group, {}))

    def test_a_corrected_advisor_gets_a_date_and_the_others_keep_theirs(self):
        site = [{"name": "Micro", "view": "Same."}, {"name": "Macro", "view": "Old."}, {"name": "Law", "view": "Same.", "updated": "2026-12-27"}]
        said = [{"name": "Micro", "view": "Same."}, {"name": "Macro", "view": "New."}, {"name": "Law", "view": "Same."}]
        self.assertEqual(panel.dated(said, site, "2026-12-29"), [site[0], {**said[1], "updated": "2026-12-29"}, site[2]])

    def refused(self, cases, clearance, accepted=()):
        return " ".join(panel.uncleared({"AAA": clearance}, cases, dict(accepted)))

    def test_nothing_goes_live_without_the_manager(self):
        cases = self.case()
        ok = {"cleared": True, "checked": cases["AAA"]["code"]}
        self.assertEqual(self.refused(cases, ok), "")
        self.assertIn("isn't cleared", " ".join(panel.uncleared({}, cases, {})))
        self.assertIn("isn't cleared", self.refused(cases, {**ok, "cleared": False}))
        self.assertIn("changed", self.refused(cases, {"cleared": True}))
        self.assertIn("still lists a problem", self.refused(cases, {**ok, "problems": [{"where": "note"}]}))

    def test_a_clearance_covers_only_what_the_manager_saw(self):
        ok = {"cleared": True, "checked": self.case()["AAA"]["code"]}
        n = self.NOTE
        for name, changed in {
                "verdict": self.case(verdict="Superb."), "sentence": self.case(note={**n, "against": []}),
                "link": self.case(note={**n, "for": [{**n["for"][0], "also": "https://c.example"}]}),
                "price": self.case(note={**n, "price": {"value": 11.0}}), "value": self.case(note={**n, "marketCap": {"value": 2.1e9}}),
                "target": self.case(note={**n, "target": {**n["target"], "value": 120.0}}), "target note": self.case(note={**n, "targetNote": "None yet."}),
                "score": self.case(scores=(3, 3)), "judge": self.case(said=("Fair.", "Superb.")),
                "filed figures": self.case(evidence={"quarterEnd": "2026-12-31"})}.items():
            with self.subTest(name):
                self.assertIn("changed", self.refused(changed, ok))

    def test_the_reason_a_score_moved_is_checked_too(self):
        first, second = (self.case(before={"AAA": 2.0}, why={"AAA": w})["AAA"] for w in ("Sales sped up.", "Sales fell 900%."))
        self.assertTrue(first["moved"])
        self.assertNotEqual(first["code"], second["code"])
        self.assertIn(("Why the score moved: Sales sped up.", []), panel.claims("Fair.", self.NOTE, first["why"]))
        self.assertIsNone(self.case(before={"AAA": 3.4}, why={"AAA": "Not needed."})["AAA"]["why"])

    def test_unconfirmed_claims_are_dropped_or_accepted_by_name(self):
        cases = self.case()
        m = {"cleared": True, "checked": cases["AAA"]["code"], "couldNotConfirm": ["One customer is 59% of sales."]}
        self.assertIn("One customer is 59%", self.refused(cases, m))
        self.assertIn("One customer is 59%", self.refused(cases, m, {"Something else.": "Fine."}))
        self.assertEqual(self.refused(cases, m, {"One customer is 59% of sales.": "The note says whose estimate it is."}), "")

    def test_the_manager_explains_wide_disagreement(self):
        cases = self.case(scores=(2, 4))
        ok = {"cleared": True, "checked": cases["AAA"]["code"]}
        self.assertIn("disagree", self.refused(cases, ok))
        self.assertEqual(self.refused(cases, {**ok, "split": "Price against growth."}), "")

    def test_the_manager_sees_both_links_and_the_target(self):
        shown = dict(panel.claims("Balanced.", {**self.NOTE, "targetNote": "Old targets."}, None))
        self.assertEqual(shown["Sales rose."], ["https://a.example", "https://b.example"])
        self.assertEqual(shown["Average analyst target: $12.00 (average)"], ["https://t.example"])
        self.assertIn("Old targets.", shown)

    def test_a_company_without_a_note_can_still_be_reviewed(self):
        c = self.case(note=False)["AAA"]
        self.assertEqual([s for s, _ in panel.claims(c["verdict"], c["note"], None)], ["Balanced.", "Sales rose 64%."])

    def test_price_to_sales_follows_a_corrected_value(self):
        self.assertEqual(self.case()["AAA"]["judgesSaw"], {})
        c = self.case(note={**self.NOTE, "marketCap": {"value": 1.7025e9}})["AAA"]
        self.assertEqual([c["filed"]["priceToSales12m"], c["judgesSaw"]["priceToSales12m"]], [5.0, 6.0])

    def test_figures_missing_from_the_filings_are_pointed_out(self):
        known = panel.figures(self.EVIDENCE, self.NOTE)
        for text, missing in {
                "Sales rose 64% to $340.5M, and it owes $2.6B.": [], "It lost $30.3M on about 127M shares, at 6 times sales.": [],
                "Profit was $126.8M, up 12.5%, on $1,200 a day.": ["$126.8M", "12.5%", "$1,200"],
                # A target isn't a growth rate, and 12 months isn't 12%.
                "It cut its target from $70 to $40. Sales rose 12%.": ["$70", "$40", "12%"],
                "Sales fell 64%, but it made $30.3M.": ["64%", "$30.3M"],
                "At 570 times sales, it signed a 900 MW deal for 3M shares.": ["570 times", "900 MW", "3M shares"],
                "Sales fell for eight quarters. On October 29, 2026 it said so.": ["eight quarters"],
                "Average target from 6ix, Dec 17: $12.00.": ["$12.00"],
                "Margins declined 7 points.": ["7 points"]}.items():
            with self.subTest(text):
                self.assertEqual(panel.unmatched(text, known), missing)

    def test_software_built_and_bought_both_count(self):
        def f(v, start="2026-01-01"):
            return {"units": {"USD": [{"start": start, "end": "2026-09-30", "val": v, "filed": "2026-11-01"}]}}
        end = dt.date(2026, 9, 30)
        self.assertEqual(panel.software({"PaymentsToDevelopSoftware": f(4), "PaymentsToAcquireSoftware": f(30)}, end)["value"], 34)
        self.assertEqual(panel.software({"PaymentsToDevelopSoftware": f(4), "PaymentsForSoftware": f(34)}, end)["value"], 34)
        self.assertIsNone(panel.software({}, end))

    def test_brief_gives_the_right_number_of_judges(self):
        d = json.loads((ROOT / "config/judges.json").read_text())
        self.assertIn(f"one of {['five', 'six', 'seven', 'eight', 'nine'][len(d['judges']) - 5]} independent judges", d["brief"][0])
        self.assertTrue(all(j["name"] and j["asks"] and j["outlook"] for j in d["judges"]))
        self.assertIn("don't score", d["manager"]["brief"][0])

    def test_published_file_has_every_judge_for_every_company(self):
        d = json.loads((ROOT / "site/data/panel.json").read_text())
        for t, c in d["companies"].items():
            self.assertEqual({len(c["scores"]), len(c["said"])}, {len(d["judges"])}, t)
            self.assertEqual(bool(c["split"]), panel.split(c["scores"]), t)


if __name__ == "__main__":
    unittest.main()
