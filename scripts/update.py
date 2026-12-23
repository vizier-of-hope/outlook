#!/usr/bin/env python3
"""Scan US-listed companies' sales and rebuild site/data/fundamentals.json.

1. Read the latest quarterly sales of every company that files with the SEC.
2. Keep those whose sales grew at least 20% in each of the last two quarters.
3. Score them from their full filings and feature the best.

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
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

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


_turn = threading.Lock()
_next = [0.0]


def fetch(path):
    """get() with retries, paced at about 7 a second (SEC allows 10).
    None when SEC has no such record."""
    for attempt in range(4):
        with _turn:
            wait = max(0.0, _next[0] - time.time())
            _next[0] = max(_next[0], time.time()) + 0.14
        time.sleep(wait)
        try:
            return get(path)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            error = e
        except OSError as e:
            error = e
        time.sleep(2 * (attempt + 1))
    raise error


def fetch_all(paths):
    """{path: record}; a record SEC could not serve is None."""
    def one(p):
        try:
            return p, fetch(p)
        except OSError as e:
            print(f"{p} FAILED: {e}", file=sys.stderr)
            return p, None

    with ThreadPoolExecutor(6) as pool:
        return dict(pool.map(one, paths))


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


# ---------- the market scan ----------

MIN_GROWTH = 20        # percent on a year ago, in each of the last two quarters
MIN_REVENUE = 25e6     # a quarter
MIN_BASE = 10e6        # the same quarter a year ago, so growth is not from almost nothing
MIN_FLOAT = 300e6      # value of publicly held shares at the last annual report
TOP = 12
PER_SECTOR = 3         # so one hot industry cannot fill the whole list
MERGER_FORMS = {"DEFM14A", "PREM14A", "DEFM14C", "PREM14C", "SC 14D9"}
MEETING_FORMS = {"PRE 14A", "PRER14A", "DEF 14A", "DEFR14A", "PREC14A", "DEFC14A"}

# SEC industry codes (SIC) grouped into plain names. The first match wins.
SECTORS = [
    ("Drugs and biotech", [(2830, 2836), (8731, 8731)]),
    ("Medical devices and labs", [(3826, 3826), (3840, 3859), (8071, 8071)]),
    ("Health care services", [(8000, 8099)]),
    ("Chips and hardware", [(3570, 3579), (3661, 3679), (3820, 3829)]),
    ("Software and internet", [(7370, 7379)]),
    ("Aerospace and defense", [(3480, 3489), (3720, 3729), (3760, 3769), (3812, 3812)]),
    ("Power equipment", [(3510, 3519), (3600, 3629), (3690, 3699)]),
    ("Oil and gas", [(1300, 1399), (2900, 2999), (3533, 3533), (4610, 4619), (4922, 4924), (5170, 5179)]),
    ("Utilities", [(4900, 4999)]),
    ("Mining and metals", [(1000, 1299), (1400, 1499), (3300, 3399)]),
    ("Construction", [(1500, 1799), (2400, 2459), (3200, 3299)]),
    ("Chemicals and materials", [(2600, 2699), (2800, 2829), (2850, 2899), (3050, 3099)]),
    ("Food and farming", [(100, 999), (2000, 2199), (5140, 5159)]),
    ("Media and telecom", [(2700, 2799), (4800, 4899), (7810, 7849)]),
    ("Travel and leisure", [(5810, 5819), (7000, 7099), (7900, 7999)]),
    ("Transport", [(4000, 4799)]),
    ("Retail and wholesale", [(5000, 5999)]),
    ("Consumer goods", [(2200, 2399), (2500, 2599), (2840, 2849), (3000, 3199), (3630, 3659), (3900, 3999)]),
    ("Machinery and vehicles", [(3400, 3899)]),
    ("Business services", [(7200, 8999)]),
]


def sector(sic):
    return next((n for n, spans in SECTORS if any(a <= sic <= b for a, b in spans)), "Other")


def is_financial(sic):
    """Banks, insurers, property and shell companies: this score isn't built for them."""
    return 6000 <= sic <= 6799


def periods(today):
    """SEC's names for each calendar quarter and year since two Januaries ago."""
    first, last = (today.year - 2) * 4, today.year * 4 + (today.month - 1) // 3
    return [f"CY{i // 4}Q{i % 4 + 1}" for i in range(first, last + 1)] + [
        f"CY{y}" for y in range(today.year - 2, today.year + 1)]


def scan(today):
    """{cik: {"end", "revenue", "growth", "before"}} for every filer with a recent
    quarter and one a year earlier, from SEC's all-company tables."""
    paths = {f"/api/xbrl/frames/us-gaap/{tag}/USD/{p}.json": tag
             for tag in REVENUE[:3] for p in periods(today)}
    facts = {}
    for path, table in fetch_all(paths).items():
        for r in (table or {}).get("data", []):
            facts.setdefault(r["cik"], {}).setdefault(paths[path], []).append({**r, "filed": ""})
    found = {}
    for cik, by_tag in facts.items():
        rev = pick({t: {"units": {"USD": f}} for t, f in by_tag.items()}, REVENUE)
        if not rev:
            continue
        ends = sorted(rev)
        g = growth(rev, ends[-1])
        if g is None or (today - day(ends[-1])).days > 200:
            continue
        found[cik] = {"end": ends[-1], "revenue": rev[ends[-1]], "growth": g,
                      "before": growth(rev, ends[-2]) if len(ends) > 1 else None}
    return found


def fast(m):
    """Growing at least 20% in both of the last two quarters, from a real base."""
    return (m["revenue"] >= MIN_REVENUE and m["growth"] >= MIN_GROWTH
            and m["revenue"] / (1 + m["growth"] / 100) >= MIN_BASE
            and (m["before"] or 0) >= MIN_GROWTH)


def merger_filed(recent, since):
    """True when a merger vote or tender offer was filed on or after `since`, or a
    sale was just announced. The vote papers follow an announcement by weeks. Until
    then the sign is extra proxy material with no shareholder meeting behind it,
    filed within days of an 8-K reporting a new agreement (item 1.01)."""
    day = dt.date.fromisoformat
    rows = [(f, d, i) for f, d, i in zip(recent["form"], recent["filingDate"], recent["items"]) if d >= since]
    if any(f in MERGER_FORMS for f, _, _ in rows):
        return True
    deals = [day(d) for f, d, i in rows if f == "8-K" and "1.01" in i.split(",")]
    meetings = [day(d) for f, d in zip(recent["form"], recent["filingDate"]) if f in MEETING_FORMS]
    return any(f == "DEFA14A" and any(abs((day(d) - x).days) <= 5 for x in deals)
               and not any(-10 <= (day(d) - m).days <= 100 for m in meetings)
               for f, d, _ in rows)


def listing(sub):
    """(ticker, exchange) of the first NYSE or Nasdaq listing, or None. Preferred
    shares ("ABC-PA") don't count: the company's ordinary shares aren't listed."""
    for t, e in zip(sub["tickers"], sub["exchanges"]):
        if e in ("NYSE", "Nasdaq") and "-P" not in t:
            return t, e.upper()
    return None


SUFFIX = re.compile(r"[,\s]+(inc|corp|corporation|co|company|ltd|limited|llc|plc|lp|l\.p|n\.?v|s\.?a|ag|holdings?|group|the|class a)\.?$", re.I)


def pretty(name):
    """A readable company name from SEC's, which is often in capitals."""
    name = re.sub(r"\s*/.*$|\s*\\.*$", "", name).strip()
    while (short := SUFFIX.sub("", name).strip(" ,.")) != name and len(short) > 2:
        name = short
    if name.isupper() and not (" " not in name and len(name) <= 4):
        name = " ".join(w if len(w) <= 3 and not re.search("[AEIOUY]", w) else w.capitalize()
                        for w in name.split())
    return name


def known_on(facts, date):
    """The same filings as they stood on a past date."""
    return {k: {"units": {n: [f for f in v if f["filed"] <= date] for n, v in c["units"].items()}}
            for k, c in facts.items()}


def latest(facts, concept, unit, before="9999"):
    """Newest reported value of a point-in-time figure, on or before a date."""
    rows = [f for f in facts.get(concept, {}).get("units", {}).get(unit, []) if f["end"] <= before]
    return max(rows, key=lambda f: (f["end"], f["filed"]))["val"] if rows else None


def goodwill_added(gaap, since):
    """Rise in goodwill, which is what buying a company leaves on the books. A
    recent listing has no older filing, so its first reported figure is the base."""
    then, now = latest(gaap, "Goodwill", "USD", since), latest(gaap, "Goodwill", "USD") or 0
    if then is None:
        filed = [f["filed"] for c in REVENUE for f in gaap.get(c, {}).get("units", {}).get("USD", [])]
        rows = gaap.get("Goodwill", {}).get("units", {}).get("USD", [])
        recent = filed and min(filed) > since
        then = min(rows, key=lambda f: f["end"])["val"] if recent and rows else 0
    return now - then


def usd(v):
    """A dollar amount as the page writes it."""
    return f"${v / 1e9:.2f}B" if v >= 1e9 else f"${v / 1e6:.{0 if v >= 10e6 else 1}f}M"


def losses(m):
    """(operating loss last quarter, the same a year earlier) in dollars, or None
    when either quarter wasn't a loss or can't be compared."""
    om, change = m["operatingMargin"], m["marginChange"]
    if om is None or change is None or not -100 <= om < 0 or om - change >= 0:
        return None
    return -om / 100 * m["revenue"], (change - om) / 100 * m["revenue"] / (1 + m["growth"] / 100)


def steps(quarters):
    """Percent change in sales on the quarter before, for the last two quarters."""
    last = [q.get("revenue") for q in quarters[-3:]]
    if len(last) < 3 or not all(v and v > 0 for v in last):
        return None
    ends = [day(q["end"]) for q in quarters[-3:]]
    if any((y - x).days > 105 for x, y in zip(ends, ends[1:])):
        return None
    return (last[2] / last[1] - 1) * 100, (last[1] / last[0] - 1) * 100


def signals(m, gaap, dei, sic=0):
    """Plain points each way, all from the filings, most telling first. The cards
    show two of each. Every line has to hold in dollars, not only in percentages."""
    up, down = [], []
    g, was, om = m["growth"], m["growthBefore"], m["operatingMargin"]
    streak = 0
    for q in reversed(m["quarters"]):
        if q["growth"] is None or q["growth"] < MIN_GROWTH:
            break
        streak += 1
    year_ago_end = (day(m["quarterEnd"]) - dt.timedelta(days=360)).isoformat()
    bought = goodwill_added(gaap, year_ago_end)
    shares, shares_then = (latest(dei, "EntityCommonStockSharesOutstanding", "shares", d)
                           for d in ("9999", year_ago_end))
    loss, step = losses(m), steps(m["quarters"])

    if was is not None and g - was >= 5:
        up.append(f"Growth on a year ago sped up to {g:,.0f}%, from {was:,.0f}% the quarter before.")
    if streak >= 4:
        up.append(f"Sales have grown more than {MIN_GROWTH}% for {'at least ' if streak == len(m['quarters']) else ''}{streak} quarters in a row.")
    if om is not None and om >= 3:
        up.append(f"It made an operating profit last quarter: {om:.0f}% of sales.")
    if loss and loss[0] < 0.9 * loss[1]:
        up.append(f"Losses are shrinking: it lost {usd(loss[0])} on operations last quarter, against {usd(loss[1])} a year earlier.")
    if (m["grossMargin"] or 0) >= 60:
        up.append(f"It keeps {m['grossMargin']:.0f} cents of each sales dollar after direct costs.")

    if bought > 0.1 * (m["revenueTTM"] or m["revenue"] * 4):
        down.append("It bought other businesses in the past year. That may explain some or even most of this growth.")
    if loss and loss[0] > 1.1 * loss[1]:
        down.append(f"Losses are growing: it lost {usd(loss[0])} on operations last quarter, against {usd(loss[1])} a year earlier.")
    elif om is not None and om < 0:
        down.append(f"It is losing money: its operating margin is \u2212{abs(om):,.{0 if om <= -1 else 1}f}%.")
    elif om is not None and om < 3:
        down.append(f"Profit is thin: operating profit was {om:.1f}% of sales last quarter."
                    if om >= 0.1 else "It only broke even on operations last quarter.")
    if sector(sic) in ("Oil and gas", "Mining and metals") or sic == 4412:
        down.append("Its sales depend on prices it doesn't set, such as oil, metals or shipping rates. Those can fall quickly.")
    if g >= 100 and step and step[0] < step[1] and step[1] > 0 and (1 + step[0] / 100) ** 4 - 1 < g / 200:
        down.append(f"The climb is slowing: sales {'rose' if step[0] >= 0 else 'fell'} {abs(step[0]):.0f}% on the quarter before, after a {step[1]:.0f}% rise in the one before that.")
    falls = sum((q["growth"] or 0) < 0 for q in m["quarters"])
    if falls >= 3:
        down.append(f"Sales are uneven: they were down on a year earlier in {falls} of the last {len(m['quarters'])} quarters.")
    if was is not None and was - g >= 5:
        down.append(f"Growth slowed to {g:,.0f}%, from {was:,.0f}% the quarter before.")
    # A bigger jump is usually a stock split, not new shares being sold.
    if shares and shares_then and 1.1 <= shares / shares_then <= 1.45:
        down.append(f"It has {(shares / shares_then - 1) * 100:.0f}% more shares than a year ago, so each one owns less of the company.")
    if m["grossMargin"] is not None and m["grossMargin"] < 25:
        down.append(f"Margins are thin: it keeps {m['grossMargin']:.0f} cents of each sales dollar after direct costs."
                    if m["grossMargin"] > 0 else "It sells at a loss: direct costs alone were more than its sales.")
    return {"for": up[:3], "against": down[:4]}


def featured(rows):
    """Tickers of the best-scoring fast growers: no speculative or watchlist
    companies, none scored on fewer than three of the four measures, and at most
    three from one industry."""
    chosen, seen = [], {}
    for r in sorted(rows, key=lambda r: (-r["score"], -r["growth"], r["ticker"])):
        if r["stance"] == "Speculative" or r.get("yourPick") or (r["float"] or MIN_FLOAT) < MIN_FLOAT:
            continue
        if len(r["scoreParts"]) < 3 or not steady(r) or seen.get(r["sector"], 0) >= PER_SECTOR:
            continue
        chosen.append(r["ticker"])
        seen[r["sector"]] = seen.get(r["sector"], 0) + 1
        if len(chosen) == TOP:
            break
    return chosen


def steady(r):
    """Fast in the latest quarter, the one before, and the year as a whole, which
    rules out a single lumpy sale."""
    return all(v is None or v >= MIN_GROWTH for v in (r["growth"], r["growthBefore"], r["growthTTM"]))


def trends(market, industry):
    """Median sales growth of each industry's listed companies, fastest first."""
    groups = {}
    for cik, m in market.items():
        sic = industry.get(str(cik), 0)
        if sic and not is_financial(sic) and m["revenue"] >= MIN_REVENUE:
            groups.setdefault(sector(sic), []).append(m)
    every = [m["growth"] for g in groups.values() for m in g]
    rows = [{"name": n, "median": round(statistics.median(m["growth"] for m in g), 1),
             "companies": len(g), "fast": sum(map(fast, g))}
            for n, g in groups.items() if len(g) >= 20 and n != "Other"]
    return {"companies": len(every), "median": round(statistics.median(every), 1),
            "sectors": sorted(rows, key=lambda r: -r["median"])}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=ROOT / "site/data/fundamentals.json")
    args = ap.parse_args()
    config = json.loads((ROOT / "config/watchlist.json").read_text())
    store = ROOT / "config/industries.json"
    industry = json.loads(store.read_text())
    picks = {c["cik"]: c for c in config["watchlist"]}
    today = dt.datetime.now(dt.timezone.utc).date()

    market = scan(today)
    print(f"{len(market)} companies with a recent quarter and one a year earlier")
    if len(market) < 2500:
        sys.exit("The market scan came back short; keeping the existing data file.")

    # Includes companies recorded as unlisted, so a new stock-market listing is noticed.
    wanted = {c for c, m in market.items() if fast(m)} | set(picks)
    # Learn the industry of companies not seen before, a few hundred at a time.
    unseen = [c for c, m in market.items() if m["revenue"] >= MIN_REVENUE and str(c) not in industry]
    path = "/submissions/CIK{:010d}.json".format
    subs = fetch_all([path(c) for c in wanted | set(unseen[:400])])
    for c in wanted | set(unseen[:400]):
        if subs[path(c)]:
            industry[str(c)] = int(subs[path(c)]["sic"] or 0) if listing(subs[path(c)]) else 0
    industry.update(config["industryFixes"])
    store.write_text(json.dumps(dict(sorted(industry.items(), key=lambda i: int(i[0]))), separators=(",", ":")) + "\n")

    since = (today - dt.timedelta(days=270)).isoformat()
    kept, deals = {}, []
    for c in wanted:
        sub = subs[path(c)]
        if not sub or not listing(sub):
            continue
        ticker = listing(sub)[0]
        if c not in picks and (is_financial(industry[str(c)]) or ticker in config["leaveOut"]):
            continue
        if c not in picks and ticker not in config["buyers"] and merger_filed(sub["filings"]["recent"], since):
            deals.append(ticker)
            continue
        kept[c] = sub

    month_ago = (today - dt.timedelta(days=30)).isoformat()
    path = "/api/xbrl/companyfacts/CIK{:010d}.json".format
    concepts = REVENUE + GROSS_PROFIT + COST + OPERATING_INCOME + ["Goodwill"]
    rows, before, failed = [], [], []

    def one(c):
        """Fetch and boil down one company; the raw filing is too big to keep."""
        ticker, exchange = listing(kept[c])
        # The SEC files NYSE American under NYSE, but live charts need its own code.
        exchange = "AMEX" if ticker in config["nyseAmerican"] else exchange
        base = {"ticker": ticker, "cik": c, "exchange": exchange,
                "name": config["names"].get(ticker) or pretty(kept[c]["name"]),
                "sector": sector(industry[str(c)])}
        if c in picks:
            base["yourPick"] = True
        try:
            facts = fetch(path(c))["facts"]
            dei = facts.get("dei", {})
            gaap = {k: facts["us-gaap"][k] for k in concepts if k in facts["us-gaap"]}
            base["float"] = latest(dei, "EntityPublicFloat", "USD")
            m = analyse(gaap)
            row = {**base, **m, "signals": signals(m, gaap, dei, industry[str(c)])}
        except Exception as e:  # one bad filing must not blank the whole site
            return {**base, "reason": str(e)}, None
        try:
            return row, {**base, **analyse(known_on(gaap, month_ago))}
        except Exception:  # nothing usable a month ago, such as a new listing
            return row, None

    with ThreadPoolExecutor(6) as pool:
        for row, old in pool.map(one, kept):
            if "reason" in row:
                failed.append({k: row[k] for k in ("ticker", "name", "reason")})
            elif row.get("yourPick") or steady(row):
                rows.append(row)
            if old:
                before.append(old)
    print(f"{len(kept)} fast growers read, {len(rows)} kept, {len(failed)} failed")
    print("Left out because of a deal:", " ".join(sorted(deals)) or "none")
    if len(failed) > 0.2 * len(kept):
        sys.exit("Too many companies failed; keeping the existing data file.")

    rows.sort(key=lambda r: (-r["score"], -r["growth"], r["ticker"]))
    top, top_then = featured(rows), set(featured(before))
    out = {
        "updated": today.isoformat(),
        "source": "SEC EDGAR company facts",
        "scanned": len(market),
        "market": trends(market, industry),
        "yourPicks": [r["ticker"] for c in picks for r in rows if r["cik"] == c],
        "top": [{"ticker": t, "new": t not in top_then} for t in top],
        "companies": rows,
        "failed": failed,
    }
    body = ",\n".join(f' "{k}": {json.dumps(v, separators=(",", ":"))}' for k, v in out.items() if k != "companies")
    lines = ",\n".join("  " + json.dumps(r, separators=(",", ":")) for r in rows)
    pathlib.Path(args.out).write_text(f'{{\n{body},\n "companies": [\n{lines}\n ]\n}}\n')
    for t in top:
        r = next(r for r in rows if r["ticker"] == t)
        print(f"{t:6}{r['score']:4} {r['growth']:6.0f}%  {r['sector']:26}{r['name']}{'  NEW' if t not in top_then else ''}")


if __name__ == "__main__":
    main()
