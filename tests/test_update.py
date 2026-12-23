import pathlib
import sys
import unittest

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


class Ideas(unittest.TestCase):
    def test_one_per_theme_and_strong_runner_up(self):
        def c(t, theme, score, stance="Strong growth", **k):
            return {"ticker": t, "theme": theme, "score": score, "stance": stance, "growth": 30, **k}

        rows = [
            c("Z", "x", 95, beingAcquired={"by": "Y"}), c("A", "x", 93), c("B", "x", 90), c("C", "x", 89),
            c("D", "y", 60), c("E", "y", 55),
            c("F", "z", 99, "Speculative"), c("G", "z", 60, yourPick=True),
            c("H", "w", 60, "Solid growth", growth=1.1), c("I", "w", 45, "Weaker growth"),
        ]
        self.assertEqual(u.ideas(rows), ["A", "B", "D"])


if __name__ == "__main__":
    unittest.main()
