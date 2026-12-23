#!/usr/bin/env python3
"""Rebuild site/data/fundamentals.json from SEC EDGAR filings.

Source: https://data.sec.gov (public domain, no key). Standard library only.
Every number on the site that comes from this file is filed data or simple
arithmetic on it; nothing is estimated.
"""
import argparse
import datetime as dt
import gzip
import json
import os
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = "https://data.sec.gov"
# SEC asks automated clients to identify themselves. Set SEC_USER_AGENT to add
# your own contact details; none are included by default.
USER_AGENT = os.environ.get("SEC_USER_AGENT") or "stock-outlook-site/1.0"

REVENUE = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
]
GROSS_PROFIT = ["GrossProfit"]
COST = ["CostOfRevenue", "CostOfGoodsAndServicesSold"]
OPERATING_INCOME = ["OperatingIncomeLoss"]


def get(path):
    req = urllib.request.Request(
        API + path, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        body = res.read()
    return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)


def day(s):
    return dt.date.fromisoformat(s)


def quarters(facts):
    """{quarter end: value} from a concept's facts, filling gaps by subtraction.

    Companies often leave a quarter out: Q4 is usually only in the full-year
    figure, and some filings carry a nine-month total without every quarter.
    When a longer period is known and all but one of its quarters are too, the
    missing quarter is the remainder. The latest filing wins for any period
    that was filed more than once.
    """
    latest = {}
    for f in facts:
        if "start" not in f:
            continue
        key = (f["start"], f["end"])
        if key not in latest or f["filed"] >= latest[key]["filed"]:
            latest[key] = f
    q, longer = {}, []
    for (start, end), f in latest.items():
        start, end = day(start), day(end)
        days = (end - start).days + 1
        if 80 <= days <= 100:
            q[end] = (start, f["val"])
        elif 170 <= days <= 380:
            longer.append((days, start, end, f["val"]))
    one = dt.timedelta(days=1)
    for days, start, end, total in sorted(longer):
        inside = sorted((s, e, v) for e, (s, v) in q.items() if s >= start and e <= end)
        if len(inside) != round(days / 91) - 1:
            continue
        gap_start, gap_end = start, end
        for s, e, _ in inside:  # walk forward to the uncovered stretch
            if (s - gap_start).days > 7:
                gap_end = s - one
                break
            gap_start = e + one
        if 80 <= (gap_end - gap_start).days + 1 <= 100:
            q[gap_end] = (gap_start, total - sum(v for _, _, v in inside))
    return {e.isoformat(): v for e, (_, v) in sorted(q.items())}


def pick(gaap, concepts):
    """Quarterly series for the concept that is most current, then largest."""
    best = {}
    for c in concepts:
        s = quarters(gaap.get(c, {}).get("units", {}).get("USD", []))
        if not s:
            continue
        end = max(s)
        if not best or (end, s[end]) > (max(best), best[max(best)]):
            best = s
    return best


def year_ago(series, end):
    """The value for the quarter that ended about a year before `end`."""
    for e, v in series.items():
        if 350 <= (day(end) - day(e)).days <= 380:
            return v
    return None


def growth(series, end):
    prev = year_ago(series, end)
    return None if not prev or prev <= 0 else (series[end] / prev - 1) * 100


def year_total(series, ends):
    """Sum of four back-to-back quarters, or None if any is missing."""
    if len(ends) != 4 or (day(ends[-1]) - day(ends[0])).days > 290:
        return None
    return sum(series[e] for e in ends)


def clamp(x, lo, hi):
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))


WEIGHTS = {"growth": 40, "acceleration": 20, "grossMargin": 20, "marginChange": 20}
RANGES = {
    "growth": (0, 80),
    "acceleration": (-20, 20),
    "grossMargin": (0, 80),
    "marginChange": (-10, 20),
}


def score(m):
    """0-100 business momentum from four filed measures.

    A measure the company does not report is left out and the others are scaled
    up to fill its weight, so a gap neither helps nor hurts.
    """
    have = [k for k in WEIGHTS if m[k] is not None]
    if "growth" not in have:
        return None, {}
    scale = 100 / sum(WEIGHTS[k] for k in have)
    parts = {k: round(WEIGHTS[k] * scale * clamp(m[k], *RANGES[k]), 1) for k in have}
    return round(sum(parts.values())), parts


def stance(m, points):
    """Speculative beats any score: revenue too small for growth rates to mean
    much, or operating losses bigger than revenue itself."""
    yearly = m["revenueTTM"] or m["revenue"] * 4
    if yearly < 100e6 or (m["operatingMargin"] or 0) < -100:
        return "Speculative"
    return "Strong growth" if points >= 70 else "Solid growth" if points >= 50 else "Weaker growth"


def margin_change(now, before):
    """Change in operating margin, in points.

    A company still losing more than its revenue gets the bottom mark whatever
    the change. If only the year-ago quarter was that bad (an IPO-year stock
    grant, for example) the comparison says little, so it is left out.
    """
    if now is None or before is None:
        return None
    if now < -100:
        return RANGES["marginChange"][0]
    return None if before < -100 else now - before


def analyse(gaap):
    rev = pick(gaap, REVENUE)
    if not rev:
        raise ValueError("no quarterly revenue in filings")
    end = max(rev)
    ends = sorted(rev)
    gp = pick(gaap, GROSS_PROFIT)
    if end not in gp:
        cost = pick(gaap, COST)
        gp = {e: rev[e] - cost[e] for e in rev if e in cost}
    op = pick(gaap, OPERATING_INCOME)

    def margin(series, e):
        return series[e] / rev[e] * 100 if e in series and rev.get(e) else None

    prior = next((e for e in ends if 350 <= (day(end) - day(e)).days <= 380), None)
    before = ends[-2] if len(ends) > 1 and (day(end) - day(ends[-2])).days < 105 else None
    g = growth(rev, end)
    g_before = growth(rev, before) if before else None
    om, om_prior = margin(op, end), margin(op, prior) if prior else None
    year, year_before = year_total(rev, ends[-4:]), year_total(rev, ends[-8:-4])
    follows = len(ends) >= 8 and (day(ends[-4]) - day(ends[-5])).days < 105
    m = {
        "quarterEnd": end,
        "revenue": rev[end],
        "revenueTTM": year,
        "growthTTM": (year / year_before - 1) * 100
        if year and year_before and year_before > 0 and follows else None,
        "growth": g,
        "growthBefore": g_before,
        "acceleration": g - g_before if g is not None and g_before is not None else None,
        "grossMargin": margin(gp, end),
        "operatingMargin": om,
        "marginChange": margin_change(om, om_prior),
        "quarters": [
            {"end": e, "revenue": rev[e], "growth": growth(rev, e)} for e in ends[-9:]
        ],
    }
    m = {k: round(v, 1) if isinstance(v, float) else v for k, v in m.items()}
    for q in m["quarters"]:
        q["growth"] = None if q["growth"] is None else round(q["growth"], 1)
    m["score"], m["scoreParts"] = score(m)
    if m["score"] is None:
        raise ValueError("no year-ago quarter to compare against")
    m["stance"] = stance(m, m["score"])
    return m


def ideas(rows):
    """Tickers to feature: the best company in each theme rated Strong or Solid
    growth with sales growing at least 20%, plus the runner-up when it also scores 70
    or more. Companies being bought are skipped, because their price follows the
    deal. Your own picks are shown separately, so they are not repeated here."""
    chosen, seen = [], {}
    for r in sorted(rows, key=lambda r: (-r["score"], r["ticker"])):
        if r.get("yourPick") or r.get("beingAcquired"):
            continue
        if r["stance"] not in ("Strong growth", "Solid growth") or r["growth"] < 20:
            continue
        n = seen.get(r["theme"], 0)
        if n == 0 or (n == 1 and r["score"] >= 70):
            chosen.append(r["ticker"])
            seen[r["theme"]] = n + 1
    return chosen


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=ROOT / "site/data/fundamentals.json")
    args = ap.parse_args()
    universe = json.loads((ROOT / "config/universe.json").read_text())
    rows, failed = [], []
    for c in universe["companies"]:
        try:
            facts = get(f"/api/xbrl/companyfacts/CIK{c['cik']:010d}.json")["facts"]
            row = {**c, **analyse(facts["us-gaap"])}
            rows.append(row)
            print(f"{c['ticker']:5} {row['quarterEnd']} score {row['score']}")
        except Exception as e:  # one bad filing must not blank the whole site
            failed.append({"ticker": c["ticker"], "name": c["name"], "reason": str(e)})
            print(f"{c['ticker']:5} FAILED: {e}", file=sys.stderr)
        time.sleep(0.25)  # well under SEC's 10 requests a second
    if len(rows) < len(universe["companies"]) * 0.8:
        sys.exit("Too many companies failed; keeping the existing data file.")
    rows.sort(key=lambda r: (-r["score"], r["ticker"]))
    out = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
        "source": "SEC EDGAR company facts",
        "themes": universe["themes"],
        "yourPicks": [c["ticker"] for c in universe["companies"] if c.get("yourPick")],
        "ideas": ideas(rows),
        "companies": rows,
        "failed": failed,
    }
    pathlib.Path(args.out).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
