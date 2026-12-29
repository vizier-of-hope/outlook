import copy
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import markets as m

LINK = "https://example.com/"


def config(**changes):
    c = {"asOf": "2026-12-28", "period": "in 2026 so far", "lead": "",
         "markets": [
             {"name": "Up", "index": "A", "currency": "USD",
              "now": {"date": "2026-12-28", "close": 110, "source": LINK},
              "then": {"date": "2025-12-26", "close": 100, "source": LINK}},
             {"name": "Home", "index": "B", "currency": "SGD",
              "now": {"date": "2026-12-28", "close": 120, "source": LINK},
              "then": {"date": "2025-12-26", "close": 100, "source": LINK}}],
         "foreign": [{"name": "Up", "currency": "USD", "amount": -2e9, "said": "", "through": "2026-12-18", "source": LINK}],
         "notes": [{"title": "", "about": "", "items": [{"name": "Up", "text": "", "source": LINK}]}],
         "rates": {"2026-12-28": {"USD": 1.14}, "2025-12-26": {"USD": 1.2}}}
    return {**c, **changes}


class Returns(unittest.TestCase):
    def test_a_falling_currency_takes_away_from_the_return(self):
        up = next(x for x in m.build(config())["markets"] if x["name"] == "Up")
        self.assertEqual((up["own"], up["fx"], up["sgd"]), (10.0, -5.0, 4.5))

    def test_singapore_is_the_same_both_ways(self):
        home = m.build(config())["markets"][0]
        self.assertEqual((home["name"], home["own"], home["fx"], home["sgd"]), ("Home", 20.0, 0.0, 20.0))

    def test_money_flows_are_changed_at_the_latest_rate(self):
        self.assertEqual(m.build(config())["foreign"][0]["sgdBillions"], -2.3)

    def test_each_close_uses_its_own_days_rate(self):
        self.assertEqual(m.needed(config()), {"2026-12-28": {"USD"}, "2025-12-26": {"USD"}})


class Checks(unittest.TestCase):
    def test_stops_if_the_dates_are_not_a_year_apart(self):
        c = config()
        c["markets"][0]["then"]["date"] = "2025-12-01"
        with self.assertRaises(SystemExit):
            m.build(c)

    def test_stops_if_a_flow_total_is_old_or_from_another_year(self):
        for changes, through in (({}, "2026-11-20"), ({}, "2027-01-04"), ({"period": "in 2027 so far"}, "2026-12-18")):
            c = config(**changes)
            c["foreign"][0]["through"] = through
            with self.assertRaises(SystemExit):
                m.build(c)

    def test_stops_if_a_note_has_no_link(self):
        c = config()
        del c["notes"][0]["items"][0]["source"]
        with self.assertRaises(SystemExit):
            m.build(c)
        c["notes"][0]["source"] = LINK
        m.build(c)

    def test_the_page_matches_the_config(self):
        saved = json.loads(m.CONFIG.read_text())
        self.assertEqual(m.build(copy.deepcopy(saved)), json.loads(m.OUT.read_text()))


if __name__ == "__main__":
    unittest.main()
