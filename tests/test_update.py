import datetime as dt
import json
import pathlib
import re
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import update as u


def fact(start, end, val, filed="2026-11-01"):
    return {"start": start, "end": end, "val": val, "filed": filed}


Q1 = fact("2025-01-01", "2025-03-31", 10)
Q2 = fact("2025-04-01", "2025-06-30", 20)
Q3 = fact("2025-07-01", "2025-09-30", 30)
YEAR = fact("2025-01-01", "2025-12-31", 100)


class Quarters(unittest.TestCase):
    def test_q4_is_year_minus_three_quarters(self):
        self.assertEqual(u.quarters([Q1, Q2, Q3, YEAR])["2025-12-31"], 40)

    def test_middle_quarter_from_nine_month_total(self):
        nine = fact("2025-01-01", "2025-09-30", 60)
        self.assertEqual(u.quarters([Q1, Q3, nine])["2025-06-30"], 20)

    def test_first_quarter_from_nine_month_total(self):
        nine = fact("2025-01-01", "2025-09-30", 60)
        self.assertEqual(u.quarters([Q2, Q3, nine])["2025-03-31"], 10)

    def test_no_guess_when_two_quarters_are_missing(self):
        self.assertEqual(u.quarters([Q1, Q2, YEAR]), {"2025-03-31": 10, "2025-06-30": 20})

    def test_restated_figure_wins(self):
        again = fact("2025-01-01", "2025-03-31", 11, "2026-12-01")
        self.assertEqual(u.quarters([again, Q1])["2025-03-31"], 11)


class YearTotal(unittest.TestCase):
    ends = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]

    def test_needs_four_back_to_back_quarters(self):
        s = dict.fromkeys(self.ends, 5)
        self.assertEqual(u.year_total(s, self.ends), 20)
        self.assertIsNone(u.year_total(s, self.ends[1:]))
        gap = ["2024-12-31"] + self.ends[1:]
        self.assertIsNone(u.year_total(dict.fromkeys(gap, 5), gap))


class Score(unittest.TestCase):
    full = {"growth": 80, "acceleration": 20, "grossMargin": 80, "marginChange": 20}

    def test_ceiling_and_floor(self):
        self.assertEqual(u.score(self.full)[0], 100)
        low = {"growth": -50, "acceleration": -90, "grossMargin": -5, "marginChange": -40}
        self.assertEqual(u.score(low)[0], 0)

    def test_missing_measure_neither_helps_nor_hurts(self):
        half = {"growth": 40, "acceleration": 0, "grossMargin": 40, "marginChange": 5}
        self.assertEqual(u.score(half)[0], 50)
        self.assertEqual(u.score({**half, "grossMargin": None})[0], 50)

    def test_one_off_margin_swings_are_ignored(self):
        self.assertIsNone(u.margin_change(-30.0, -242.0))
        self.assertEqual(u.margin_change(10.0, 4.0), 6.0)

    def test_deep_losses_get_the_bottom_mark(self):
        self.assertEqual(u.margin_change(-249.0, -423.0), -10)

    def test_tiny_revenue_is_speculative_whatever_the_score(self):
        self.assertEqual(u.stance({"revenueTTM": 30e6, "revenue": 9e6, "operatingMargin": 5}, 95), "Speculative")
        self.assertEqual(u.stance({"revenueTTM": None, "revenue": 400e6, "operatingMargin": None}, 75), "Strong growth")

    def test_losses_bigger_than_revenue_are_speculative(self):
        m = {"revenueTTM": 380e6, "revenue": 170e6, "operatingMargin": -249}
        self.assertEqual(u.stance(m, 100), "Speculative")


def row(ticker, sector, score, **k):
    return {"ticker": ticker, "sector": sector, "score": score, "stance": "Strong growth", "float": 1e9,
            "growth": 40, "growthBefore": 40, "growthTTM": 40,
            "scoreParts": {"growth": 20, "acceleration": 10, "grossMargin": 10}, **k}


class Featured(unittest.TestCase):
    def test_at_most_three_from_one_industry(self):
        rows = [row(t, "x", 90 - i) for i, t in enumerate("ABCDE")] + [row("Z", "y", 50)]
        self.assertEqual(u.featured(rows), ["A", "B", "C", "Z"])

    def test_leaves_out_what_does_not_belong(self):
        rows = [
            row("SPEC", "a", 99, stance="Speculative"), row("MINE", "b", 98, yourPick=True),
            row("TINY", "c", 97, float=50e6), row("ONCE", "d", 96, growthBefore=-5),
            row("LUMP", "e", 95, growthTTM=2), row("THIN", "h", 94, scoreParts={"growth": 60, "acceleration": 30}), row("GOOD", "f", 60), row("NEW", "g", 55, float=None, growthTTM=None),
        ]
        self.assertEqual(u.featured(rows), ["GOOD", "NEW"])

    def test_stops_at_twelve(self):
        self.assertEqual(len(u.featured([row(str(i), str(i), 80) for i in range(20)])), u.TOP)


class Scan(unittest.TestCase):
    def test_needs_two_fast_quarters_and_real_sales(self):
        m = {"revenue": 30e6, "growth": 25, "before": 30}
        self.assertTrue(u.fast(m))
        self.assertFalse(u.fast({**m, "before": 5}))
        self.assertFalse(u.fast({**m, "before": None}))
        self.assertFalse(u.fast({**m, "revenue": 5e6}))
        self.assertFalse(u.fast({**m, "revenue": 90e6, "growth": 5000}))

    def test_periods_reach_back_far_enough_for_a_year_on_year_fourth_quarter(self):
        p = u.periods(dt.date(2027, 2, 1))
        self.assertEqual((p[0], p[12]), ("CY2024Q1", "CY2027Q1"))
        self.assertIn("CY2025", p)

    def test_recent_merger_vote_is_spotted(self):
        recent = {"form": ["10-Q", "DEFM14A"], "filingDate": ["2026-11-01", "2026-09-01"], "items": ["", ""]}
        self.assertTrue(u.merger_filed(recent, "2026-03-01"))
        self.assertFalse(u.merger_filed(recent, "2026-10-01"))

    def test_announced_sale_is_spotted_before_the_vote_papers(self):
        sale = {"form": ["DEFA14A", "8-K", "DEF 14A"], "filingDate": ["2026-12-15", "2026-12-15", "2026-04-29"],
                "items": ["", "1.01,8.01,9.01", ""]}
        self.assertTrue(u.merger_filed(sale, "2026-03-28"))
        # The same papers around an annual meeting, or with no new agreement, are routine.
        self.assertFalse(u.merger_filed({**sale, "filingDate": ["2026-12-15", "2026-12-15", "2026-11-20"]}, "2026-03-28"))
        self.assertFalse(u.merger_filed({**sale, "items": ["", "2.02,9.01", ""]}, "2026-03-28"))

    def test_only_nyse_and_nasdaq_count_as_listed(self):
        self.assertIsNone(u.listing({"tickers": ["ABCD"], "exchanges": ["OTC"]}))
        self.assertEqual(u.listing({"tickers": ["AB", "CD"], "exchanges": [None, "Nasdaq"]}), ("CD", "NASDAQ"))

    def test_industry_groups(self):
        for sic, name in ((3674, "Chips and hardware"), (2834, "Drugs and biotech"), (7372, "Software and internet"),
                          (3760, "Aerospace and defense"), (3533, "Oil and gas"), (3559, "Machinery and vehicles")):
            self.assertEqual(u.sector(sic), name)

    def test_readable_names(self):
        for raw, name in (("TWIST BIOSCIENCE CORP", "Twist Bioscience"), ("Rubrik, Inc.", "Rubrik"),
                          ("CUBIC CORP /DE/", "Cubic"), ("VSE CORP", "VSE"), ("Credo Technology Group Holding Ltd", "Credo Technology")):
            self.assertEqual(u.pretty(raw), name)

    def test_past_view_ignores_later_filings(self):
        facts = {"Revenues": {"units": {"USD": [fact("2025-01-01", "2025-03-31", 1, "2025-05-01"), Q3]}}}
        self.assertEqual(len(u.known_on(facts, "2025-06-01")["Revenues"]["units"]["USD"]), 1)

    def test_january_still_reaches_back_for_an_odd_financial_year(self):
        # A year ending in September 2025 starts in October 2024.
        for day in (dt.date(2026, 12, 31), dt.date(2027, 1, 2), dt.date(2027, 9, 30)):
            self.assertIn("CY2024Q4", u.periods(day))


class Signals(unittest.TestCase):
    base = {"growth": 60.0, "growthBefore": 40.0, "operatingMargin": -12.0, "marginChange": 9.0, "grossMargin": 70.0,
            "revenue": 30e6, "revenueTTM": 100e6, "quarterEnd": "2026-09-30", "quarters": [{"growth": 60.0}, {"growth": 60.0}]}

    def test_points_match_the_numbers(self):
        s = u.signals(self.base, {}, {})
        self.assertIn("sped up to 60%, from 40%", s["for"][0])
        self.assertIn("\u221212%", s["against"][0])

    def test_purchased_growth_is_flagged(self):
        gw = {"Goodwill": {"units": {"USD": [
            {"end": "2025-09-30", "val": 0, "filed": "2025-11-01"}, {"end": "2026-09-30", "val": 50e6, "filed": "2026-11-01"}]}}}
        self.assertIn("bought other businesses", u.signals(self.base, gw, {})["against"][0])

    def test_losses_are_compared_in_dollars(self):
        # A better margin on five times the sales can still be a bigger loss.
        s = u.signals({**self.base, "growth": 400.0, "revenue": 250e6, "operatingMargin": -13.0, "marginChange": 17.0}, {}, {})
        self.assertFalse(any("shrinking" in t for t in s["for"]))
        self.assertIn("lost $32M on operations last quarter, against $15M", s["against"][0])
        s = u.signals({**self.base, "operatingMargin": -5.0, "marginChange": 25.0}, {}, {})
        self.assertTrue(any("Losses are shrinking: it lost $1.5M" in t for t in s["for"]))

    def test_a_sliver_of_profit_is_not_a_strength(self):
        s = u.signals({**self.base, "operatingMargin": 0.9}, {}, {})
        self.assertFalse(any("operating profit" in t for t in s["for"]))
        self.assertIn("0.9% of sales", s["against"][0])

    def test_no_negative_cents_or_minus_zero(self):
        s = u.signals({**self.base, "operatingMargin": -0.0, "grossMargin": -3.0}, {}, {})["against"]
        self.assertIn("It only broke even on operations last quarter.", s)
        self.assertTrue(any("sells at a loss" in x for x in s))
        s = u.signals({**self.base, "operatingMargin": -0.3, "marginChange": None}, {}, {})["against"]
        self.assertIn("\u22120.3%", s[0])

    def test_prices_a_company_does_not_set_are_flagged(self):
        for sic in (4412, 1311):
            self.assertTrue(any("doesn't set" in t for t in u.signals(self.base, {}, {}, sic)["against"]))
        self.assertFalse(any("doesn't set" in t for t in u.signals(self.base, {}, {}, 7372)["against"]))

    def test_a_jump_that_is_mostly_over_is_flagged(self):
        def after(*sales):
            ends = ("2026-03-31", "2026-06-30", "2026-09-30")
            return u.signals({**self.base, "growth": 146.0, "quarters": [
                {"end": e, "revenue": r * 1e6, "growth": 100.0} for e, r in zip(ends, sales)]}, {}, {})["against"]
        self.assertTrue(any("rose 3% on the quarter before, after a 44% rise" in t for t in after(325, 468, 482)))
        self.assertFalse(any("slowing" in t for t in after(300, 400, 560)))

    def test_uneven_sales_are_flagged(self):
        q = [{"growth": g} for g in (6.0, -14.0, 22.0, -11.0, -13.0, 16.0, -30.0, 50.0, 60.0)]
        self.assertTrue(any("4 of the last 9 quarters" in t for t in u.signals({**self.base, "quarters": q}, {}, {})["against"]))

    def test_cash_and_debt_warnings(self):
        def points(**k):
            m = {"cash": 100e6, "debt": None, "fromOperations": 10e6, "months": 12, "capex": None, "spentOn": "equipment and buildings", **k}
            return u.money_points({"capexMonths": m["months"], "capexAgainst": m["fromOperations"], **m})
        self.assertEqual(points(fromOperations=-93.5e6, cash=90.5e6, months=9)[2], ["cash"])
        self.assertEqual(points(fromOperations=-10e6)[2], [])  # ten years of cash left
        self.assertEqual(points(debt=979e6, cash=66e6, fromOperations=60e6)[2], ["debt"])
        self.assertEqual(points(debt=700e6, cash=454e6, fromOperations=800e6)[2], [])
        self.assertEqual(points(debt=226e6, cash=213e6, fromOperations=-12e6)[2], [])  # cash nearly covers it
        self.assertEqual(points(debt=165e6, cash=81e6, fromOperations=-7e6)[2], ["debt"])
        self.assertEqual(points(fromOperations=13e9, capex=48e9, months=9, cash=90e9)[2], ["spending"])
        self.assertIn("no debt found", points()[0][0])

    def test_new_listing_is_judged_from_its_first_figure(self):
        def gaap(first_filed):
            return {"Revenues": {"units": {"USD": [fact("2025-01-01", "2025-03-31", 1, first_filed)]}},
                    "Goodwill": {"units": {"USD": [{"end": "2026-06-30", "val": 50e6, "filed": "2026-08-01"},
                                                   {"end": "2026-09-30", "val": 52e6, "filed": "2026-11-01"}]}}}
        self.assertEqual(u.goodwill_added(gaap("2026-08-01"), "2025-10-05"), 2e6)   # listed this year
        self.assertEqual(u.goodwill_added(gaap("2025-05-01"), "2025-10-05"), 52e6)  # had none a year ago

    def test_stock_split_is_not_called_dilution(self):
        def shares(now):
            return {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
                {"end": "2025-09-30", "val": 100, "filed": "2025-11-01"}, {"end": "2026-10-30", "val": now, "filed": "2026-11-01"}]}}}
        self.assertTrue(any("20% more shares" in t for t in u.signals(self.base, {}, shares(120))["against"]))
        self.assertFalse(any("more shares" in t for t in u.signals(self.base, {}, shares(300))["against"]))



class Money(unittest.TestCase):
    @staticmethod
    def at(val, end="2026-09-30"):
        return {"units": {"USD": [{"end": end, "val": val, "filed": "2026-11-01"}]}}

    def test_debt_is_the_total_or_the_sum_of_its_parts(self):
        gaap = {"LongTermDebtNoncurrent": self.at(665), "LongTermDebtCurrent": self.at(35), "LongTermDebt": self.at(700)}
        self.assertEqual(u.money(gaap, "2026-09-30")["debt"], 700)
        del gaap["LongTermDebt"]
        self.assertEqual(u.money(gaap, "2026-09-30")["debt"], 700)

    def test_debt_due_this_year_is_not_counted_twice(self):
        gaap = {"LongTermDebt": self.at(2938), "SecuredLongTermDebt": self.at(2938), "LongTermDebtNoncurrent": self.at(2566),
                "LongTermDebtCurrent": self.at(372)}
        self.assertEqual(u.debt(gaap, "2026-09-30"), 2938)

    def test_convertible_notes_on_their_own_line_are_added(self):
        gaap = {"LongTermDebt": self.at(1716), "LongTermDebtNoncurrent": self.at(1672), "LongTermDebtCurrent": self.at(44),
                "ConvertibleDebt": self.at(884)}
        self.assertEqual(u.debt(gaap, "2026-09-30"), 2600)
        self.assertEqual(u.debt({"ConvertibleLongTermNotesPayable": self.at(1319), "DebtInstrumentCarryingAmount": self.at(1319)}, "2026-09-30"), 1319)

    def test_missing_debt_is_unknown_not_zero(self):
        self.assertIsNone(u.money({"LongTermDebt": self.at(5, "2025-12-31")}, "2026-09-30")["debt"])

    def test_cash_includes_short_term_investments(self):
        gaap = {"CashAndCashEquivalentsAtCarryingValue": self.at(27), "ShortTermInvestments": self.at(185)}
        self.assertEqual(u.money(gaap, "2026-09-30")["cash"], 212)

    def test_software_counts_as_spending_unless_already_included(self):
        def nine(v):
            return {"units": {"USD": [fact("2026-01-01", "2026-09-30", v)]}}
        cash = {"NetCashProvidedByUsedInOperatingActivities": nine(67)}
        gaap = {**cash, "PaymentsToAcquirePropertyPlantAndEquipment": nine(3), "PaymentsToDevelopSoftware": nine(52)}
        self.assertEqual([u.money(gaap, "2026-09-30")[k] for k in ("capex", "spentOn")], [55, "equipment, buildings and software"])
        gaap["PaymentsToAcquireSoftware"] = nine(30)  # built and bought are different spending
        self.assertEqual(u.money(gaap, "2026-09-30")["capex"], 85)
        gaap["PaymentsForSoftware"] = nine(82)  # the same two in one line
        self.assertEqual(u.money(gaap, "2026-09-30")["capex"], 85)
        gaap = {**cash, "PaymentsToAcquireProductiveAssets": nine(55), "PaymentsToDevelopSoftware": nine(52)}
        self.assertEqual(u.money(gaap, "2026-09-30")["capex"], 55)

    def test_software_alone_can_raise_the_spending_warning(self):
        def nine(v):
            return {"units": {"USD": [fact("2026-01-01", "2026-09-30", v)]}}
        gaap = {"CashAndCashEquivalentsAtCarryingValue": self.at(90e6), "NetCashProvidedByUsedInOperatingActivities": nine(10e6),
                "PaymentsToDevelopSoftware": nine(52e6)}
        m = u.money(gaap, "2026-09-30")
        self.assertEqual([m["capex"], m["spentOn"]], [52e6, "software"])
        self.assertEqual(u.money_points(m)[2], ["spending"])
        self.assertIn("$52M on software in the past 9 months", u.money_points(m)[1][0])

    def test_spending_and_cash_cover_the_same_months(self):
        year = [fact("2025-10-01", "2025-12-31", 5), fact("2026-01-01", "2026-03-31", 5), fact("2026-04-01", "2026-06-30", 5), fact("2026-07-01", "2026-09-30", 5)]
        so_far = lambda v: fact("2026-01-01", "2026-09-30", v)
        gaap = {"NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [*year, so_far(15)]}},
                "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [*year, so_far(15)]}}}
        self.assertEqual([u.money(gaap, "2026-09-30")[k] for k in ("fromOperations", "months", "capex")], [20, 12, 20])
        gaap["PaymentsToDevelopSoftware"] = {"units": {"USD": [so_far(9)]}}  # only known for nine months
        m = u.money(gaap, "2026-09-30")
        self.assertEqual([m[k] for k in ("capex", "capexMonths", "capexAgainst")], [24, 9, 15])
        self.assertEqual([m[k] for k in ("fromOperations", "months")], [20, 12])  # cash and debt checks keep the full year

    def test_lines_added_by_hand_count_only_for_their_quarter(self):
        nine = lambda v: {"units": {"USD": [fact("2026-01-01", "2026-09-30", v)]}}
        gaap = {"CashAndCashEquivalentsAtCarryingValue": self.at(90e6), "NetCashProvidedByUsedInOperatingActivities": nine(100e6),
                "PaymentsToAcquirePropertyPlantAndEquipment": nine(80e6), "LongTermDebt": self.at(300e6)}
        own = {"quarterEnd": "2026-09-30", "debt": {"notes": 280e6, "royalties": 90e6}, "spending": {"9": {"deposits": 70e6}, "12": {"deposits": 99e6}},
               "spentOn": "planes and deposits", "says": "Includes deposits.", "leavesOut": "Leaves out deposits.", "sources": ["https://a.example"]}
        m = u.money(gaap, "2026-09-30", own)
        self.assertEqual([m[k] for k in ("debt", "capex", "capexMonths", "spentOn")], [370e6, 150e6, 9, "planes and deposits"])
        self.assertEqual(m["byHand"], {"text": "Includes deposits.", "sources": ["https://a.example"]})
        self.assertIn("$150M on planes and deposits in the past 9 months", u.money_points(m)[1][0])
        m = u.money(gaap, "2026-09-30", {**own, "quarterEnd": "2026-06-30"})  # read from an older filing
        self.assertEqual([m[k] for k in ("debt", "capex", "spentOn")], [300e6, 80e6, "equipment and buildings"])
        self.assertEqual(m["byHand"], {"text": "Leaves out deposits.", "sources": []})
        self.assertNotIn("byHand", u.money(gaap, "2026-09-30"))

    def test_the_file_of_lines_added_by_hand(self):
        for ticker, own in json.loads((u.ROOT / "config/ownlabels.json").read_text()).items():
            if ticker == "readMe":
                continue
            with self.subTest(ticker):
                self.assertTrue(own["leavesOut"] and own["sources"] and all(s.startswith("https://www.sec.gov/") for s in own["sources"]))
                self.assertTrue(own.get("debt") or own["spentOn"])
                parts = [sum(own["spending"]["12"].values())] if "spending" in own else list(own["debt"].values()) + [sum(v for k, v in own["debt"].items() if "royalty" in k)]
                said = float(re.search(r"\$(\d+)M", own["says"])[1])
                self.assertTrue(any(abs(said * 1e6 - v) < 0.6e6 for v in parts), "the sum in `says` doesn't match the figures")

    def test_edited_and_uncovered_notes_are_marked(self):
        notes = {"AAA": {"read": "Tea."}, "BBB": {"read": "Coffee."}, "CCC": {"read": "Milk."}}
        panel = {"companies": {"AAA": {"note": u.fingerprint({"read": "Tea."})}, "BBB": {"note": u.fingerprint({"read": "Cocoa."})}}}
        self.assertEqual(u.unchecked(notes, panel), ["BBB", "CCC"])

    def test_cash_flow_uses_the_year_so_far_when_a_year_is_not_filed(self):
        gaap = {"NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [fact("2026-01-01", "2026-09-30", 13)]}}}
        self.assertEqual(u.totals(gaap, u.OPERATING_CASH, "2026-09-30"), {9: 13})


class History(unittest.TestCase):
    def test_days_from_both_copies_are_kept_once_each(self):
        a = {"days": [{"date": "2026-12-23", "top": [["AAA", 90]]}], "names": {"AAA": "A"}}
        b = {"days": [{"date": "2026-12-23", "top": [["AAA", 91]]}, {"date": "2026-12-24", "top": []}], "names": {"BBB": "B"}}
        days, names = u.saved_days(a, b)
        self.assertEqual([d["date"] for d in days], ["2026-12-23", "2026-12-24"])
        self.assertEqual(names, {"AAA": "A", "BBB": "B"})
        self.assertEqual(u.saved_days(None, None), ([], {}))

    def test_a_corrected_day_beats_the_live_copy(self):
        fixed = {"date": "2027-01-01", "top": [["AAA", 90]], "corrected": "2027-01-02"}
        wrong = {"date": "2027-01-01", "top": [["BBB", 80]]}
        self.assertEqual(u.saved_days({"days": [fixed]}, {"days": [wrong]})[0], [fixed])

    def test_unreadable_live_history_stops_publishing(self):
        def refuse(*_, **__):
            raise urllib.error.URLError("down")
        with mock.patch.object(u.urllib.request, "urlopen", refuse), mock.patch.object(u.time, "sleep"):
            with self.assertRaises(OSError):
                u.live_history("https://example.com/")

    def test_leavers_get_a_reason(self):
        rows = [{"ticker": "AAA", "name": "A", "score": 95}, {"ticker": "BBB", "name": "B", "score": 70}]
        c = u.changes(["AAA"], {"BBB": 90, "CCC": 88, "DDD": 80}, "2026-11-23", rows, ["DDD"], {"CCC": "C", "DDD": "D"})
        self.assertEqual(c["joined"], ["AAA"])
        self.assertEqual([x["name"] for x in c["left"]], ["B", "C", "D"])
        self.assertIn("fell to 70 from 90", c["left"][0]["why"])
        self.assertIn("20% limit", c["left"][1]["why"])
        self.assertIn("being bought", c["left"][2]["why"])

    def test_the_panel_covers_the_whole_top_12(self):
        def row(i, sector):
            return {"ticker": f"T{i}", "score": 100 - i, "growth": 50.0, "growthBefore": 50.0, "growthTTM": 50.0,
                    "stance": "Strong growth", "sector": sector, "float": None, "scoreParts": {"a": 1, "b": 1, "c": 1}}
        rows = [row(i, f"S{i % 6}") for i in range(60)]
        self.assertEqual(u.judged(rows)[:12], u.featured(rows))
        self.assertEqual(len(set(u.judged(rows))), u.POOL)


if __name__ == "__main__":
    unittest.main()
