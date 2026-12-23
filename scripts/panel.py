#!/usr/bin/env python3
"""Prepare the evidence for the panel of AI judges, and publish what they decide.

  python scripts/panel.py evidence DIR   write DIR/evidence.json from SEC filings and the site's notes
  (five separate AI judges read it, using config/judges.json, and write DIR/judge1.json to judge5.json)
  python scripts/panel.py publish DIR    check them, and write site/data/panel.json

`publish` also needs DIR/verdicts.json: one sentence per ticker summing up the five.
Don't run `evidence` while update.py is running: together they would exceed SEC's limits.
"""
import datetime as dt
import json
import pathlib
import statistics
import sys

import update as u

ROOT = pathlib.Path(__file__).resolve().parent.parent
BALANCE = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "shortTermInvestments": ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "longTermDebt": ["LongTermDebtNoncurrent", "ConvertibleNotesPayableNoncurrent", "ConvertibleLongTermNotesPayable",
                     "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"],
    "currentDebt": ["LongTermDebtCurrent", "DebtCurrent", "ConvertibleNotesPayableCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "totalLiabilities": ["Liabilities"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "goodwill": ["Goodwill"], "inventory": ["InventoryNet"],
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
    return max(rows, key=lambda f: f["filed"])["val"] if rows else None


def evidence(folder):
    data = json.loads((ROOT / "site/data/fundamentals.json").read_text())
    notes = json.loads((ROOT / "site/data/notes.json").read_text())
    by = {c["ticker"]: c for c in data["companies"]}
    wanted = [t["ticker"] for t in data["top"]] + data["yourPicks"]
    path = "/api/xbrl/companyfacts/CIK{:010d}.json".format
    facts = u.fetch_all([path(by[t]["cik"]) for t in wanted])
    out = {}
    for t in wanted:
        c, note = by[t], notes.get(t)
        gaap, end = facts[path(c["cik"])]["facts"]["us-gaap"], u.day(c["quarterEnd"])
        value = ((note or {}).get("marketCap") or {}).get("value")
        out[t] = {
            "name": c["name"], "industry": c["sector"], "onList": "watchlist" if c.get("yourPick") else "top 12",
            "growthScoreOnSite": c["score"], "scoreParts": c["scoreParts"], "quarterEnd": c["quarterEnd"],
            "salesByQuarter": [(q["end"], q["revenue"], q["growth"]) for q in c["quarters"]],
            **{k: c[k] for k in ("revenueTTM", "growthTTM", "grossMargin", "operatingMargin", "marginChange")},
            "balance": {k: near(gaap, v, end) for k, v in BALANCE.items()},
            "yearToDate": {k: near(gaap, v, end) for k, v in FLOWS.items()},
            "dilutedShares": {"now": shares(gaap, end), "yearAgo": shares(gaap, end - dt.timedelta(days=365))},
            "priceToSales12m": round(value / c["revenueTTM"], 1) if value and c["revenueTTM"] else None,
            "priceToLatestQuarterTimesFour": round(value / c["revenue"] / 4, 1) if value else None,
            # A note replaces the automatic points on the page, so visitors see one or the other.
            "shownOnSite": note or c["signals"],
        }
    body = {"readMe": "US dollars unless marked. null means not found in the filing data, not zero.",
            "siteFinding": "In the site's own 15-year test, its growth score did not predict share returns.", "companies": out}
    (folder / "evidence.json").write_text(json.dumps(body, indent=1, ensure_ascii=False))
    print(f"{len(out)} companies:", " ".join(out), "\nWithout a note, so no price:", " ".join(t for t in out if t not in notes) or "none")


def check(judges, verdicts, tickers):
    """Problems that must be fixed before the verdicts go on the site."""
    wrong = [f"judge {i}: no valid score or verdict for {t}" for i, j in enumerate(judges, 1) for t in tickers
             if j.get(t, {}).get("score") not in (1, 2, 3, 4, 5) or not j[t].get("verdict")]
    return wrong + [f"verdicts.json: nothing for {t}" for t in tickers if not verdicts.get(t)]


def publish(folder):
    read = lambda f: json.loads((folder / f).read_text())
    companies = read("evidence.json")["companies"]
    people = json.loads((ROOT / "config/judges.json").read_text())["judges"]
    judges, verdicts = [read(f"judge{i}.json") for i in range(1, len(people) + 1)], read("verdicts.json")
    if wrong := check(judges, verdicts, companies):
        sys.exit("\n".join(wrong))
    now = {c["ticker"]: c["quarterEnd"] for c in json.loads((ROOT / "site/data/fundamentals.json").read_text())["companies"]}
    out = {t: {"quarterEnd": c.get("quarterEnd") or now[t], "verdict": verdicts[t],
               "scores": [j[t]["score"] for j in judges], "said": [j[t]["verdict"] for j in judges]}
           for t, c in companies.items()}
    (ROOT / "site/data/panel.json").write_text(json.dumps({
        "judged": dt.datetime.now(dt.timezone.utc).date().isoformat(),
        "judges": [{k: p[k] for k in ("name", "asks")} for p in people], "companies": out}, indent=1, ensure_ascii=False) + "\n")
    for t, c in sorted(out.items(), key=lambda x: -statistics.mean(x[1]["scores"])):
        print(f"{t:6}{statistics.mean(c['scores']):.1f}  {c['scores']}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("evidence", "publish"):
        sys.exit(__doc__)
    {"evidence": evidence, "publish": publish}[sys.argv[1]](pathlib.Path(sys.argv[2]))
