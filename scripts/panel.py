#!/usr/bin/env python3
"""Prepare the evidence for the panel of AI judges, and publish what they decide.

  python scripts/panel.py evidence DIR   write DIR/evidence.json from SEC filings and the site's notes
  (seven separate AI judges read it, using config/judges.json, and write DIR/judge1.json to judge7.json)
  python scripts/panel.py publish DIR    check them, and write site/data/panel.json

`publish` also needs, in DIR:
  verdicts.json  one sentence per ticker summing up all the judges
  prices.json    {"asOf": "2026-12-22", "fund": 728.70, "prices": {"TICKER": 12.34}}: closing prices, all on
                 the same day, for SPY (a fund that tracks the S&P 500) and for every company ever judged
                 (run `python scripts/panel.py tracked` for the list). A company that split its shares since
                 the last review goes in "splits": {"TICKER": 2} for a 2-for-1. One that was bought or
                 delisted goes in "gone": ["TICKER"] and keeps its last price.
  why.json       one sentence for each company whose average moved by MOVED or more; the script names them
Don't run `evidence` while update.py is running: together they would exceed SEC's limits.
"""
import datetime as dt
import json
import pathlib
import statistics
import sys

import update as u

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORD = ROOT / "site/data/record.json"
MOVED = 0.4  # with seven judges, three of them moving a point; less than that is mostly noise
BALANCE = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "shortTermInvestments": ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "longTermDebt": ["LongTermDebtNoncurrent", "ConvertibleNotesPayableNoncurrent", "ConvertibleLongTermNotesPayable",
                     "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"],
    "currentDebt": ["LongTermDebtCurrent", "DebtCurrent", "ConvertibleNotesPayableCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "totalLiabilities": ["Liabilities"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "goodwill": ["Goodwill"], "inventory": ["InventoryNet"],
    "unpaidCustomerBills": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent", "AccountsNotesAndLoansReceivableNetCurrent"],
}
FLOWS = {
    "operatingCashFlow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "operatingIncome": ["OperatingIncomeLoss"], "netIncome": ["NetIncomeLoss", "ProfitLoss"],
    "stockCompensation": ["ShareBasedCompensation"], "stockSold": ["ProceedsFromIssuanceOfCommonStock"],
    "acquisitions": ["PaymentsToAcquireBusinessesNetOfCashAcquired"], "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
}


def near(gaap, concepts, end, unit="USD"):
    """The first concept with a figure dated within 20 days of `end`. Totals over a
    period come back for the longest one, which is the year to date."""
    for name in concepts:
        rows = [f for f in gaap.get(name, {}).get("units", {}).get(unit, []) if abs((u.day(f["end"]) - end).days) <= 20]
        if rows:
            f = max(rows, key=lambda f: (f["end"], (u.day(f["end"]) - u.day(f.get("start", f["end"]))).days, f["filed"]))
            return {"concept": name, "value": f["val"], "from": f.get("start"), "to": f["end"]}
    return None


def shares(gaap, end):
    rows = [f for f in gaap.get("WeightedAverageNumberOfDilutedSharesOutstanding", {}).get("units", {}).get("shares", [])
            if "start" in f and 80 <= (u.day(f["end"]) - u.day(f["start"])).days <= 100 and abs((u.day(f["end"]) - end).days) <= 20]
    val = max(rows, key=lambda f: f["filed"])["val"] if rows else None
    return val if val and val < 5e10 else None  # a few companies file this in thousands by mistake


def evidence(folder):
    data = json.loads((ROOT / "site/data/fundamentals.json").read_text())
    notes = json.loads((ROOT / "site/data/notes.json").read_text())
    by = {c["ticker"]: c for c in data["companies"]}
    top = {t["ticker"] for t in data["top"]}
    wanted = data["judged"] + data["yourPicks"]
    path = "/api/xbrl/companyfacts/CIK{:010d}.json".format
    facts = u.fetch_all([path(by[t]["cik"]) for t in wanted])
    out = {}
    for t in wanted:
        c, note = by[t], notes.get(t)
        gaap, end = facts[path(c["cik"])]["facts"]["us-gaap"], u.day(c["quarterEnd"])
        value = ((note or {}).get("marketCap") or {}).get("value")
        out[t] = {
            "name": c["name"], "industry": c["sector"], "onList": "watchlist" if c.get("yourPick") else "fastest growers" if t in top else "next best growth scores",
            "growthScoreOnSite": c["score"], "scoreParts": c["scoreParts"], "quarterEnd": c["quarterEnd"],
            "salesByQuarter": [(q["end"], q["revenue"], q["growth"]) for q in c["quarters"]],
            **{k: c[k] for k in ("revenueTTM", "growthTTM", "grossMargin", "operatingMargin", "marginChange")},
            "siteCashAndDebtCheck": c["money"],
            "balance": {k: near(gaap, v, end) for k, v in BALANCE.items()},
            "yearAgo": {k: near(gaap, BALANCE[k], end - dt.timedelta(days=365)) for k in ("inventory", "unpaidCustomerBills")},
            "yearToDate": {k: near(gaap, v, end) for k, v in FLOWS.items()},
            "dilutedShares": {"now": shares(gaap, end), "yearAgo": shares(gaap, end - dt.timedelta(days=365))},
            "priceToSales12m": round(value / c["revenueTTM"], 1) if value and c["revenueTTM"] else None,
            "priceToLatestQuarterTimesFour": round(value / c["revenue"] / 4, 1) if value else None,
            # A note replaces the automatic points on the page, so visitors see one or the other.
            "shownOnSite": note or c["signals"],
        }
    body = {"readMe": "US dollars unless marked. null means not found in the filing data, not zero.",
            "siteFinding": "In the site's own 15-year test, its growth score did not predict share returns.", "companies": out}
    # One line for each figure, so the judges can read every company in full.
    line = lambda v: json.dumps(v, ensure_ascii=False)
    (folder / "evidence.json").write_text("{\n" + "".join(f" {line(k)}: {line(v)},\n" for k, v in body.items() if k != "companies")
        + ' "companies": {\n' + ",\n".join(f"  {line(t)}: {{\n" + ",\n".join(f"   {line(k)}: {line(v)}" for k, v in c.items()) + "\n  }"
                                          for t, c in out.items()) + "\n }\n}\n")
    print(f"{len(out)} companies:", " ".join(out), "\nWithout a note, so no price:", " ".join(t for t in out if t not in notes) or "none")


def check(judges, verdicts, tickers):
    """Problems that must be fixed before the verdicts go on the site."""
    wrong = [f"judge {i}: no valid score or verdict for {t}" for i, j in enumerate(judges, 1) for t in tickers
             if j.get(t, {}).get("score") not in (1, 2, 3, 4, 5) or not j[t].get("verdict")]
    return wrong + [f"verdicts.json: nothing for {t}" for t in tickers if not verdicts.get(t)]


def rounds():
    return json.loads(RECORD.read_text())["rounds"] if RECORD.exists() else []


def tracked(past):
    return sorted({t for r in past for t in r["prices"]})


def log(past, today, scores, growth, top, quote):
    """The track record with this review added. Prices are for every company ever
    judged, so none quietly drops out of the results when it leaves the list."""
    past = [r for r in past if r["judged"] != today]  # a second review on one day replaces the first
    prices, gone, splits = quote["prices"], quote.get("gone", []), quote.get("splits", {})
    need = set(scores) | set(tracked(past))
    if missing := sorted(t for t in need if not prices.get(t) and t not in gone) or not quote.get("fund"):
        raise ValueError(f"prices.json: no price for {missing if missing is not True else 'the fund'}")
    for r in past:
        r["prices"] = {t: round(v / splits.get(t, 1), 4) for t, v in r["prices"].items()}
    last = past[-1]["prices"] if past else {}
    return past + [{"judged": today, "priced": quote["asOf"], "fund": quote["fund"], "scores": scores, "growth": growth, "top": top,
                    "prices": {t: prices.get(t) or last[t] for t in sorted(need)}}]


def publish(folder):
    read = lambda f: json.loads((folder / f).read_text())
    companies = read("evidence.json")["companies"]
    people = json.loads((ROOT / "config/judges.json").read_text())["judges"]
    judges, verdicts = [read(f"judge{i}.json") for i in range(1, len(people) + 1)], read("verdicts.json")
    if wrong := check(judges, verdicts, companies):
        sys.exit("\n".join(wrong))
    data = json.loads((ROOT / "site/data/fundamentals.json").read_text())
    now = {c["ticker"]: c["quarterEnd"] for c in data["companies"]}
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    averages = {t: round(statistics.mean(j[t]["score"] for j in judges), 1) for t in companies}
    before = {t: s for r in rounds() if r["judged"] != today for t, s in r["scores"].items()}
    moved = [t for t, s in averages.items() if t in before and abs(s - before[t]) >= MOVED - 0.01]
    why = read("why.json") if (folder / "why.json").exists() else {}
    if unexplained := [f"{t} ({before[t]} to {averages[t]})" for t in moved if not why.get(t)]:
        sys.exit("why.json: say in one sentence why these moved: " + ", ".join(unexplained))
    record = log(rounds(), today, averages, {c["ticker"]: c["score"] for c in data["companies"] if c["ticker"] in companies},
                 [t["ticker"] for t in data["top"]], read("prices.json"))
    out = {t: {"quarterEnd": c.get("quarterEnd") or now[t], "verdict": verdicts[t],
               "scores": [j[t]["score"] for j in judges], "said": [j[t]["verdict"] for j in judges],
               "was": before.get(t), "why": why[t] if t in moved else None}
           for t, c in companies.items()}
    (ROOT / "site/data/panel.json").write_text(json.dumps({
        "judged": today,
        "judges": [{k: p[k] for k in ("name", "asks")} for p in people], "companies": out}, indent=1, ensure_ascii=False) + "\n")
    RECORD.write_text('{\n "rounds": [\n' + ",\n".join("  " + json.dumps(r, separators=(",", ":")) for r in record) + "\n ]\n}\n")
    for t, c in sorted(out.items(), key=lambda x: -statistics.mean(x[1]["scores"])):
        print(f"{t:6}{statistics.mean(c['scores']):.1f}  {c['scores']}")


if __name__ == "__main__":
    if sys.argv[1:] == ["tracked"]:
        sys.exit(print("SPY", *tracked(rounds())))
    if len(sys.argv) != 3 or sys.argv[1] not in ("evidence", "publish"):
        sys.exit(__doc__)
    {"evidence": evidence, "publish": publish}[sys.argv[1]](pathlib.Path(sys.argv[2]))
