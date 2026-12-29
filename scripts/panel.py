#!/usr/bin/env python3
"""Prepare the evidence for the panel of AI judges, and publish what they decide.

  python scripts/panel.py evidence DIR   write DIR/evidence.json from SEC filings and the site's notes
  (seven separate AI judges read it, using config/judges.json, and write DIR/judge1.json to judge7.json)
  python scripts/panel.py facts DIR      write DIR/facts.json: the ranked companies at four levels (each business, its
                                         share price, the economy, and ownership, tax and law)
  (four separate AI advisors read it, using "advisors" in config/judges.json, and write DIR/advisor1.json to
  advisor4.json. Each critiques the list at one level and doesn't score it. `facts` needs verdicts.json, and
  up-to-date share price ranges, economy facts and ownership facts in config/levels.json.)
  python scripts/panel.py review DIR     write DIR/review.json: everything the manager has to check
  (a separate AI manager checks it, using "manager" in config/judges.json, and writes DIR/manager.json)
  python scripts/panel.py publish DIR    check them, and write site/data/panel.json
  python scripts/panel.py correct DIR    publish corrections to advisors and notes between reviews. The manager has to
                                         clear them first. Scores, verdicts and the track record stay as they are.
  python scripts/panel.py rescore DIR TICKER...  the same, and publish new scores for the companies named, after all
                                         seven judges scored them again on corrected facts. The track record keeps the
                                         first scores and lists the new ones apart.

`review` needs, in DIR:
  verdicts.json  one sentence per ticker summing up all the judges
  why.json       one sentence for each company whose average moved by MOVED or more; the script names them
Run it again after fixing what the manager found, and have the manager check the changes. `publish` stops
unless every company is cleared and nothing the manager saw has changed since.

`publish` also needs:
  prices.json    {"asOf": "2026-12-22", "fund": 728.70, "prices": {"TICKER": 12.34}}: closing prices, all on
                 the same day, for SPY (a fund that tracks the S&P 500) and for every company ever judged
                 (run `python scripts/panel.py tracked` for the list). A company that split its shares since
                 the last review goes in "splits": {"TICKER": 2} for a 2-for-1. One that was bought or
                 delisted goes in "gone": ["TICKER"] and keeps its last price.
  accepted.json  only if the manager couldn't confirm a claim that you are keeping: {"the manager's exact
                 words": "why it stays"}
Don't run `evidence` while update.py is running: together they would exceed SEC's limits.
"""
import datetime as dt
import json
import pathlib
import re
import statistics
import sys

import update as u

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORD = ROOT / "site/data/record.json"
SPLIT = 2  # the manager explains why the judges disagree when they are this many points apart
ADVISORS = "_advisors"  # their key in review.json and manager.json
LIMITS = {"view": 25, "point": 35, "reason": 22, "challenge": 40, "ask": 25}  # words in each part of an advisor's answer
FRESH = 21  # days; older share price ranges have to be looked up again before the advisors use them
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
    "intangiblesBought": ["PaymentsToAcquireIntangibleAssets"],
    "operatingIncome": ["OperatingIncomeLoss"], "netIncome": ["NetIncomeLoss", "ProfitLoss"],
    "stockCompensation": ["ShareBasedCompensation"], "stockSold": ["ProceedsFromIssuanceOfCommonStock", "ProceedsFromIssuanceOrSaleOfEquity", "ProceedsFromIssuanceInitialPublicOffering"],
    "preferredStockSold": ["ProceedsFromIssuanceOfPreferredStockAndPreferenceStock", "ProceedsFromIssuanceOfConvertiblePreferredStock"],
    "otherEquitySold": ["ProceedsFromOtherEquity", "ProceedsFromIssuanceOfPrivatePlacement"],
    "acquisitions": ["PaymentsToAcquireBusinessesNetOfCashAcquired"], "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
}

DIVIDENDS = ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends", "PaymentsOfOrdinaryDividends"]


def near(gaap, concepts, end, unit="USD"):
    """The first concept with a figure dated within 20 days of `end`. Totals over a
    period come back for the longest one, which is the year to date."""
    for name in concepts:
        rows = [f for f in gaap.get(name, {}).get("units", {}).get(unit, []) if abs((u.day(f["end"]) - end).days) <= 20]
        if rows:
            f = max(rows, key=lambda f: (f["end"], (u.day(f["end"]) - u.day(f.get("start", f["end"]))).days, f["filed"]))
            return {"concept": name, "value": f["val"], "from": f.get("start"), "to": f["end"]}
    return None


def software(gaap, end):
    """Building software and buying it are different spending, so both count. One label covers the two together."""
    built, bought, together = (near(gaap, [c], end) for c in u.SOFTWARE)
    if built and bought and (built["from"], built["to"]) == (bought["from"], bought["to"]):
        built = {**built, "concept": f"{built['concept']} + {bought['concept']}", "value": built["value"] + bought["value"]}
    return max((x for x in (built, bought, together) if x), key=lambda x: (x["to"], x["value"]), default=None)


def price_to_sales(note, year, quarter):
    value = (note.get("marketCap") or {}).get("value")
    return {"priceToSales12m": round(value / year, 1) if value and year else None,
            "priceToLatestQuarterTimesFour": round(value / quarter / 4, 1) if value else None}


def shares(gaap, end):
    rows = [f for f in gaap.get("WeightedAverageNumberOfDilutedSharesOutstanding", {}).get("units", {}).get("shares", [])
            if "start" in f and 80 <= (u.day(f["end"]) - u.day(f["start"])).days <= 100 and abs((u.day(f["end"]) - end).days) <= 20]
    val = max(rows, key=lambda f: f["filed"])["val"] if rows else None
    return val if val and val < 5e10 else None  # a few companies file this in thousands by mistake


def by_line(companies):
    """JSON with one line for each field, so an AI can read every company in full."""
    line = lambda v: json.dumps(v, ensure_ascii=False)
    return "{\n" + ",\n".join(f"{line(t)}: {{\n" + ",\n".join(f" {line(k)}: {line(v)}" for k, v in c.items()) + "\n}" for t, c in companies.items()) + "\n}"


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
        out[t] = {
            "name": c["name"], "industry": c["sector"], "onList": "watchlist" if c.get("yourPick") else "fastest growers" if t in top else "next best growth scores",
            "growthScoreOnSite": c["score"], "scoreParts": c["scoreParts"], "quarterEnd": c["quarterEnd"],
            "salesByQuarter": [(q["end"], q["revenue"], q["growth"]) for q in c["quarters"]],
            **{k: c[k] for k in ("revenueTTM", "growthTTM", "grossMargin", "operatingMargin", "marginChange")},
            "siteCashAndDebtCheck": c["money"],
            "balance": {k: near(gaap, v, end) for k, v in BALANCE.items()},
            "yearAgo": {k: near(gaap, BALANCE[k], end - dt.timedelta(days=365)) for k in ("inventory", "unpaidCustomerBills")},
            "yearToDate": {**{k: near(gaap, v, end) for k, v in FLOWS.items()}, "softwareSpending": software(gaap, end)},
            "dilutedShares": {"now": shares(gaap, end), "yearAgo": shares(gaap, end - dt.timedelta(days=365))},
            **price_to_sales(note or {}, c["revenueTTM"], c["revenue"]),
            # A note replaces the automatic points on the page, so visitors see one or the other.
            "shownOnSite": note or c["signals"],
        }
    body = {"readMe": "US dollars unless marked. null means not found in the filing data, not zero.",
            "siteFinding": "In the site's own 15-year test, its growth score did not predict share returns.", "companies": out}
    line = lambda v: json.dumps(v, ensure_ascii=False)
    (folder / "evidence.json").write_text("{\n" + "".join(f" {line(k)}: {line(v)},\n" for k, v in body.items() if k != "companies")
        + f' "companies": {by_line(out)}\n}}\n')
    print(f"{len(out)} companies:", " ".join(out), "\nWithout a note, so no price:", " ".join(t for t in out if t not in notes) or "none")


def check(judges, verdicts, tickers):
    """Problems that must be fixed before the verdicts go on the site."""
    wrong = [f"judge {i}: no valid score or verdict for {t}" for i, j in enumerate(judges, 1) for t in tickers
             if j.get(t, {}).get("score") not in (1, 2, 3, 4, 5) or not j[t].get("verdict")]
    return wrong + [f"verdicts.json: nothing for {t}" for t in tickers if not verdicts.get(t)]


def figures(filed, note):
    """The filed figures by kind, so that a percentage can't be matched with a score or a number of months."""
    quarters, cash = filed.get("salesByQuarter", []), filed.get("siteCashAndDebtCheck", {})
    lines = [x["value"] for k in ("balance", "yearAgo", "yearToDate") for x in filed.get(k, {}).values() if x]
    kinds = {
        "money": [filed.get("revenueTTM"), *(q[1] for q in quarters), *(cash.get(k) for k in ("cash", "debt", "fromOperations", "capex", "capexAgainst")),
                  *lines, *((note.get(k) or {}).get("value") for k in ("price", "marketCap"))],
        "percent": [*(q[2] for q in quarters), *(filed.get(k) for k in ("growthTTM", "grossMargin", "operatingMargin", "marginChange"))],
        "times": [filed.get("priceToSales12m"), filed.get("priceToLatestQuarterTimesFour")],
        "shares": list(filed.get("dilutedShares", {}).values())}
    return {k: [n for n in v if n is not None] for k, v in kinds.items()}


ABOUT = r"(?: (?:by|about|only|just|nearly|almost|over|roughly|another|more than|at least))*\s*$"
UP, DOWN, LOST, MADE = (re.compile(rf"\b(?:{words}){ABOUT}", re.I) for words in (
    "rose|risen|grew|grown|up|jumped|climbed|increased|gained", "fell|fallen|down|dropped|declined|decreased|shrank|slipped",
    "lost|loses|losing|loss of|losses of|used|used up|burned", "made|earned|profit of|profits of|brought in|bring in"))
FIGURE = re.compile(r"(?P<dollar>\$)?(?P<n>\d+(?:,\d{3})*(?:\.\d+)?)(?P<scale>[MBT]\b)?(?![A-Za-z])(?P<pct>%)?(?:[ -](?P<unit>[A-Za-z]+))?"
                    r"|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve) (?:quarters|years)\b")
MONTH = re.compile(r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(?:\d+, )?$")


def unmatched(text, known):
    """Figures in `text` that aren't among the filed ones, allowing for rounding. It only shows
    that a number exists in the filings, not that the sentence uses it correctly."""
    out = []
    for m in FIGURE.finditer(text):
        before, n = text[:m.start()], m["n"]
        if n and not (m["dollar"] or m["pct"] or m["scale"]) and (MONTH.search(before) or re.fullmatch(r"(?:19|20)\d\d", n)):
            continue  # a date
        kind = ("money" if m["dollar"] else "percent" if m["pct"] or m["unit"] in ("point", "points")
                else m["unit"] if m["unit"] in ("times", "shares") else None) if n else None
        scale = {"M": 1e6, "B": 1e9, "T": 1e12}.get(m["scale"], 1)
        pool = known.get(kind, [])
        # "Fell 12%" has to match a fall, "lost $30M" a loss.
        if kind == "percent" and DOWN.search(before) or kind == "money" and LOST.search(before):
            pool = [-x for x in pool if x < 0]
        elif kind == "percent" and UP.search(before) or kind == "money" and MADE.search(before):
            pool = [x for x in pool if x > 0]
        digits = (n or "").replace(",", "")
        slack = 0.51 * scale * 10 ** -len(digits.partition(".")[2])
        if kind == "times":
            slack = max(slack, float(digits) / 100)  # "about 570 times" for 571
        if not any(abs(float(digits) * scale - abs(x)) <= slack for x in pool):
            out.append(m[0] if kind != "money" and not m["pct"] else m[0].split(" ")[0].rstrip("-"))
    return out


def claims(verdict, note, why):
    """(text, links) for everything a visitor reads about a company, apart from the judges."""
    links = lambda p: [x for x in (p.get("source"), p.get("also")) if x]
    points = [*([note["read"]] if note.get("read") else []), *note["for"], *note["against"]]
    out = [(verdict, []), *((p, []) if isinstance(p, str) else (p["text"], links(p)) for p in points)]
    if target := note.get("target"):
        out.append((f"Average analyst target: ${target['value']:.2f} ({target['note']})", links(target)))
    out += [(note[k], []) for k in ("targetNote", "marketCapNote") if note.get(k)]
    return out + ([(f"Why the score moved: {why}", [])] if why else [])


def split(scores):
    return max(scores) - min(scores) >= SPLIT


def build(companies, notes, signals, judges, verdicts, before, why):
    """{ticker: case}: all that the manager checks and `publish` puts on the site. The code covers the
    whole case, so a clearance ends when any of it changes: the note with its price, target and links,
    the verdict, the judges' scores and sentences, the reason a score moved, or the filed figures."""
    out = {}
    for t, c in companies.items():
        note = notes.get(t) or signals.get(t) or c["shownOnSite"]  # without a note, the page shows the automatic points
        said = [j[t] for j in judges]
        scores = [a["score"] for a in said]
        average = round(statistics.mean(scores), 1)
        moved = t in before and abs(average - before[t]) >= MOVED - 0.01
        # Prices in the note may have been corrected since the evidence was gathered.
        filed = {**{k: v for k, v in c.items() if k != "shownOnSite"}, **price_to_sales(note, c["revenueTTM"], c["salesByQuarter"][-1][1])}
        case = {"verdict": verdicts[t], "note": note, "said": [[a["score"], a["verdict"]] for a in said], "why": why.get(t) if moved else None, "filed": filed}
        out[t] = {**case, "code": u.fingerprint(case), "scores": scores, "average": average, "was": before.get(t), "moved": moved,
                  "judgesSaw": {k: c[k] for k in ("priceToSales12m", "priceToLatestQuarterTimesFour") if c[k] != filed[k]}}
    return out


AI = re.compile(r"\bAI\b|data cent(?:er|re)", re.I)


def close_up(filed):
    """How one business is doing, from its filings. The change on a year ago needs the same label both times."""
    def then_and_now(k):
        now, ago = filed["balance"].get(k), filed["yearAgo"].get(k)
        if not now or not ago or now["concept"] != ago["concept"] or ago["value"] <= 0:
            return None
        return {"now": now["value"], "yearAgo": ago["value"], "change%": round((now["value"] / ago["value"] - 1) * 100)}
    return {"salesGrowthLatestQuarter%": filed["salesByQuarter"][-1][2], "grossMargin%": filed["grossMargin"], "operatingMargin%": filed["operatingMargin"],
            "operatingMarginChangeInPoints": filed["marginChange"], "cashFromOperations12Months": filed["siteCashAndDebtCheck"]["fromOperations"],
            "unpaidCustomerBills": then_and_now("unpaidCustomerBills"), "unsoldStock": then_and_now("inventory")}


def share_price(price, seen):
    """Where a price stands in its 12-month range and against its average over the last 50 and 200 trading days."""
    if not price or not seen:
        return None
    gap = lambda k: round((price["value"] / seen[k] - 1) * 100, 1) if seen.get(k) else None
    return {"price": price["value"], "priceAsOf": price["asOf"], "12MonthLow": seen["low"], "12MonthHigh": seen["high"],
            "fromHigh%": gap("high"), "aboveLow%": gap("low"), "from50DayAverage%": gap("average50"), "from200DayAverage%": gap("average200"),
            "rangeAsOf": seen["asOf"], "source": seen["source"], **({"recent": seen["recent"]} if seen.get("recent") else {})}


def together(cases, picks, rules, levels, filings):
    """The ranked companies at four levels, for the advisors. The watchlist is left out: the visitor chose it."""
    ranked = {t: c for t, c in cases.items() if t not in picks}
    text = lambda c: " ".join(s for s, _ in claims(c["verdict"], c["note"], None))
    count = lambda found: {"count": len(found), "companies": found}
    which = lambda test: count([t for t, c in ranked.items() if test(c)])
    value = lambda c: (c["note"].get("marketCap") or {}).get("value")
    industries = {}
    for t, c in ranked.items():
        industries.setdefault(c["filed"]["industry"], []).append(t)
    flags = lambda c: c["filed"]["siteCashAndDebtCheck"]["flags"]
    prices = {t: share_price(c["note"].get("price"), levels["prices"].get(t)) for t, c in ranked.items()}
    fell = lambda by: count([t for t, p in prices.items() if p and p["fromHigh%"] <= -by])
    paid = filings.get("dividends", {})
    return {
        "readMe": "Facts about the companies the panel ranked. Counts are of these companies only. US dollars unless marked. null means not found, not zero. `notesMentionAIOrDataCenters` doesn't prove that AI drives a company's sales, so read the note. `severalKindsOfShare` lists every company with more than one, from its SEC cover page: the rest have one kind.",
        "ranked": len(ranked),
        "byIndustry": dict(sorted(industries.items(), key=lambda x: -len(x[1]))),
        "notesMentionAIOrDataCenters": which(lambda c: AI.search(text(c))),
        "worthUnder2B": which(lambda c: value(c) and value(c) < 2e9), "worthUnder10B": which(lambda c: value(c) and value(c) < 1e10),
        "operatingLossLatestQuarter": which(lambda c: (c["filed"]["operatingMargin"] or 0) < 0),
        "operationsUsedCashOver12Months": which(lambda c: (c["filed"]["siteCashAndDebtCheck"]["fromOperations"] or 0) < 0),
        "cashOrDebtWarning": which(flags),
        "halfOrMoreBelow12MonthHigh": fell(50),
        "aFifthOrMoreBelow12MonthHigh": fell(20),
        "above200DayAverage": count([t for t, p in prices.items() if p and (p["from200DayAverage%"] or 0) > 0]),
        "panelScore4OrMore": which(lambda c: c["average"] >= 4), "panelScoreUnder2.5": which(lambda c: c["average"] < 2.5),
        "economy": levels["economy"], "ownership": levels["ownership"],
        # US tax rules treat these differently. SEC's record leaves the place out for a few companies.
        "severalKindsOfShare": [t for t in filings.get("severalKinds", []) if t in ranked], "setUpOutsideTheUS": filings.get("abroad", {}), "dividendsPaid": {t: paid[t] for t in ranked if t in paid},
        "generalFacts": rules,
        "companies": {t: {"name": c["filed"]["name"], "industry": c["filed"]["industry"], "panelScore": c["average"], "judgesScores": c["scores"], "value": value(c),
                          "priceToSales": c["filed"]["priceToSales12m"], "warnings": flags(c), "business": close_up(c["filed"]), "sharePrice": prices[t],
                          "text": [s for s, _ in claims(c["verdict"], c["note"], None)], "sources": sorted({x for _, l in claims(c["verdict"], c["note"], None) for x in l})}
                      for t, c in ranked.items()}}


def check_advice(said, facts):
    """Problems with the advisors' answers: missing parts, long ones, unknown companies, or links to pages that weren't read for them."""
    shared = {x["source"] for k in ("generalFacts", "economy", "ownership") for x in facts[k]}
    # A line about one company may also link to that company's own sources.
    def known(t):
        c = facts["companies"].get(t) or {}
        price = c.get("sharePrice") or {}
        return shared | {*c.get("sources", []), price.get("source"), price.get("recent", {}).get("source")}
    anywhere = set().union(*(known(t) for t in facts["companies"])) if facts["companies"] else shared
    wrong = []
    for i, a in enumerate(said, 1):
        points, best, worst, challenge = (a.get(k) or [] for k in ("points", "strongest", "weakest", "challenge"))
        named = [*best, *worst, *([challenge] if challenge else [])]
        if not a.get("view") or not a.get("ask") or not 2 <= len(points) <= 3 or not (2 <= len(best) <= 3 and 2 <= len(worst) <= 3 and challenge) or not all(p.get("text") for p in [*points, *named]):
            wrong.append(f"advisor {i}: needs a view, a question, a challenge, two or three points, and two or three companies on each side")
            continue
        wrong += [f"advisor {i}: {p.get('company')} isn't one of the ranked companies" for p in named if p.get("company") not in facts["companies"]]
        wrong += [f"advisor {i}: {t} is both strongest and weakest" for t in {p.get("company") for p in best} & {p.get("company") for p in worst}]
        wrong += [f"advisor {i}: links to a page that isn't in the facts: {p['source']}" for p in points if p.get("source") and p["source"] not in anywhere]
        wrong += [f"advisor {i}: links {p.get('company')} to a page that isn't in its facts: {p['source']}" for p in named if p.get("source") and p["source"] not in known(p.get("company"))]
        parts = [("view", a["view"]), ("ask", a["ask"]), ("challenge", challenge["text"]), *(("point", p["text"]) for p in points), *(("reason", p["text"]) for p in [*best, *worst])]
        wrong += [f"advisor {i}: {len(t.split())} words, and the limit for a {k} is {LIMITS[k]}: {t}" for k, t in parts if len(t.split()) > LIMITS[k]]
    return wrong


def stale(levels, ranked):
    """Share price ranges that are missing or too old for the advisors to use."""
    old = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=FRESH)).isoformat()
    return [t for t in ranked if levels["prices"].get(t, {}).get("asOf", "") < old]


def advice(folder, cases):
    """The advisors' case for the manager. Its clearance ends if their text or any fact they were given changes."""
    config = json.loads((ROOT / "config/judges.json").read_text())["advisors"]
    if not (folder / "filings.json").exists():
        sys.exit("Run `panel.py facts DIR` first, then the four advisors.")
    picks, levels = u.site_file("fundamentals")["yourPicks"], json.loads((ROOT / "config/levels.json").read_text())
    if old := stale(levels, [t for t in cases if t not in picks]):
        sys.exit(f"config/levels.json: look up the share price range again for {' '.join(old)}")
    facts = together(cases, picks, config["facts"], levels, json.loads((folder / "filings.json").read_text()))
    read = lambda i: json.loads((folder / f"advisor{i}.json").read_text()) if (folder / f"advisor{i}.json").exists() else {}
    answers = [read(i) for i in range(1, len(config["people"]) + 1)]
    keep = lambda x: {k: x[k] for k in ("company", "text", "source") if x.get(k)}
    said = [{**{k: p[k] for k in ("name", "level", "covers", "asks")}, "view": a.get("view"), "ask": a.get("ask"), "challenge": keep(a.get("challenge") or {}),
             **{k: [keep(x) for x in a.get(k) or []] for k in ("points", "strongest", "weakest")}} for p, a in zip(config["people"], answers)]
    return {"said": said, "facts": facts, "wrong": check_advice(answers, facts), "code": u.fingerprint({"said": said, "facts": facts})}


def set_up_abroad(records):
    """{ticker: country}. For US companies, SEC repeats the state's code instead of naming a country."""
    places = {t: (r["stateOfIncorporation"], r["stateOfIncorporationDescription"]) for t, r in records.items()}
    return {t: name for t, (code, name) in places.items() if name and name != code}


def one_kind(facts, end):
    """Whether a company has one kind of share. If it has more, SEC's record has no single count from its latest cover page."""
    counts = facts.get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    return any(u.day(f["end"]) >= end for f in counts)


def write_facts(folder):
    data = u.site_file("fundamentals")
    judged = {c["ticker"]: c for c in data["companies"] if c["ticker"] in data["judged"]}
    path, filed = ({t: form.format(c["cik"]) for t, c in judged.items()} for form in ("/submissions/CIK{:010d}.json", "/api/xbrl/companyfacts/CIK{:010d}.json"))
    records = u.fetch_all([*path.values(), *filed.values()])
    if missing := [t for t in judged if not records[path[t]] or not records[filed[t]]]:
        sys.exit(f"SEC didn't answer for {' '.join(missing)}, so run this again.")
    several = [t for t, c in judged.items() if not one_kind(records[filed[t]]["facts"], u.day(c["quarterEnd"]))]
    known = {x.get("company") for x in json.loads((ROOT / "config/levels.json").read_text())["ownership"]}
    if missing := [t for t in several if t not in known]:
        sys.exit(f"config/levels.json: {' '.join(missing)} has more than one kind of share, so add who controls the votes to `ownership`.")
    paid = {t: near(records[filed[t]]["facts"]["us-gaap"], DIVIDENDS, u.day(c["quarterEnd"])) for t, c in judged.items()}
    (folder / "filings.json").write_text(json.dumps({
        "abroad": set_up_abroad({t: records[p] for t, p in path.items()}), "severalKinds": several,
        "dividends": {t: {k: p[k] for k in ("value", "from", "to")} for t, p in paid.items() if p and p["value"]}}) + "\n")
    facts = advice(folder, gather(folder)[2])["facts"]
    (folder / "facts.json").write_text(by_line({k: v if isinstance(v, dict) else {"is": v} for k, v in facts.items()}) + "\n")
    print(f"{facts['ranked']} companies.", ", ".join(f"{k}: {v['count']}" for k, v in facts.items() if isinstance(v, dict) and "count" in v))


def today():
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def gather(folder):
    """The judges, their answers and every company's case. `review` and `publish` both start here."""
    read = lambda f: json.loads((folder / f).read_text()) if (folder / f).exists() else {}
    people = json.loads((ROOT / "config/judges.json").read_text())["judges"]
    companies, judges, verdicts = read("evidence.json")["companies"], [read(f"judge{i}.json") for i in range(1, len(people) + 1)], read("verdicts.json")
    if wrong := check(judges, verdicts, companies):
        sys.exit("\n".join(wrong))
    before = scores_before(track_record(), today())
    signals = {c["ticker"]: c["signals"] for c in u.site_file("fundamentals")["companies"]}
    cases = build(companies, u.site_file("notes"), signals, judges, verdicts, before, read("why.json"))
    if unexplained := [f"{t} ({c['was']} to {c['average']})" for t, c in cases.items() if c["moved"] and not c["why"]]:
        sys.exit("why.json: say in one sentence why these moved: " + ", ".join(unexplained))
    return people, judges, cases


def review(folder):
    _, judges, cases = gather(folder)
    manager = json.loads((folder / "manager.json").read_text()) if (folder / "manager.json").exists() else {}
    out = {}
    for t, c in cases.items():
        known, m = figures(c["filed"], c["note"]), manager.get(t, {})
        out[t] = {
            "code": c["code"], "needsCheck": m.get("cleared") is not True or m.get("checked") != c["code"], "judgesDisagree": split(c["scores"]),
            "claims": [{"text": s, "sources": links, "notInFiledFigures": unmatched(s, known)} for s, links in claims(c["verdict"], c["note"], c["why"])],
            "judges": [{"judge": i, **{k: j[t].get(k) for k in ("score", "confidence", "verdict", "deciding", "misleading")}} for i, j in enumerate(judges, 1)],
            "judgesSaw": c["judgesSaw"], "price": c["note"].get("price"), "marketCap": c["note"].get("marketCap"), "filed": c["filed"]}
    group = advice(folder, cases)
    if group["wrong"]:
        sys.exit("\n".join(group["wrong"]))
    m = manager.get(ADVISORS, {})
    group_review = {
        "code": group["code"], "needsCheck": m.get("cleared") is not True or m.get("checked") != group["code"],
        "claims": [{"advisor": a["name"], "level": a["level"], "part": part, **({"company": p["company"]} if p.get("company") else {}), "text": p["text"], "sources": [p["source"]] if p.get("source") else []}
                   for a in group["said"] for part, p in [("view", {"text": a["view"]}), *((k, p) for k in ("points", "strongest", "weakest") for p in a[k]),
                                                          ("challenge", a["challenge"]), ("ask", {"text": a["ask"]})]],
        "facts": group["facts"]}
    (folder / "review.json").write_text(by_line({**out, ADVISORS: group_review}) + "\n")
    print(f"{len(out)} companies, {sum(len(c['claims']) for c in out.values())} claims.",
          f"{sum(bool(x['notInFiledFigures']) for c in out.values() for x in c['claims'])} have a figure that needs its source opened.",
          "\nFor the manager to check:", " ".join(t for t, c in {**out, ADVISORS: group_review}.items() if c["needsCheck"]) or "none",
          "\nJudges disagree:", " ".join(t for t, c in out.items() if c["judgesDisagree"]) or "none")


def uncleared(manager, cases, accepted):
    """Reasons the manager's check doesn't cover what is about to be published."""
    wrong = []
    for t, c in cases.items():
        m = manager.get(t, {})
        if m.get("cleared") is not True:
            wrong.append(f"manager.json: {t} isn't cleared")
        elif m.get("checked") != c["code"]:
            wrong.append(f"{t}: something changed after the manager checked it, so run review and have it checked again")
        elif m.get("problems"):
            wrong.append(f"manager.json: {t} is cleared but still lists a problem")
        if split(c.get("scores", [0])) and not m.get("split"):
            wrong.append(f"manager.json: say why the judges disagree on {t}")
        wrong += [f"{t}: the manager couldn't confirm this, so drop the claim or say in accepted.json why it stays: {x}"
                  for x in m.get("couldNotConfirm") or [] if not accepted.get(x)]
    return wrong


def track_record():
    """`rounds`: every review. `rescored`: new scores given between reviews, which don't count in the results."""
    return {"rounds": [], "rescored": [], **(json.loads(RECORD.read_text()) if RECORD.exists() else {})}


def scores_before(record, today):
    """The latest score of every company before today."""
    past = sorted((r for r in record["rounds"] + record["rescored"] if r["judged"] != today), key=lambda r: r["judged"])
    return {t: s for r in past for t, s in r["scores"].items()}


def save_record(record):
    lines = lambda k: f' "{k}": [\n' + ",\n".join("  " + json.dumps(r, separators=(",", ":")) for r in record[k]) + "\n ]"
    RECORD.write_text("{\n" + ",\n".join(lines(k) for k in ("rounds", "rescored") if record[k]) + "\n}\n")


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


def dated(said, published, day):
    """The advisors' answers, with the day for any that changed since the ones on the site."""
    old = {a["name"]: a for a in published}
    same = lambda a: a["name"] in old and {k: v for k, v in old[a["name"]].items() if k != "updated"} == a
    return [old[a["name"]] if same(a) else {**a, "updated": day} for a in said]


def entry(t, case, manager, notes):
    """What the site shows about one judged company."""
    return {"quarterEnd": case["filed"]["quarterEnd"], "verdict": case["verdict"], "scores": case["scores"], "said": [s for _, s in case["said"]],
            "split": manager[t]["split"] if split(case["scores"]) else None, "was": case["was"], "why": case["why"],
            "note": u.fingerprint(notes[t]) if t in notes else None}


def correct(folder, rescored=()):
    path = ROOT / "site/data/panel.json"
    panel, cases = json.loads(path.read_text()), gather(folder)[2]
    group = advice(folder, cases)
    read = lambda f: json.loads((folder / f).read_text()) if (folder / f).exists() else {}
    manager, site_notes = read("manager.json"), u.site_file("notes")
    prints = {t: u.fingerprint(n) for t, n in site_notes.items()}
    notes = [t for t, c in panel["companies"].items() if t in cases and t in prints and prints[t] != c["note"]]
    wrong = group["wrong"] + uncleared(manager, {**{t: cases[t] for t in {**dict.fromkeys(notes), **dict.fromkeys(rescored)} if t in cases}, ADVISORS: group}, read("accepted.json"))
    wrong += [f"{t} isn't a judged company" for t in rescored if t not in cases or t not in panel["companies"]]
    # The advisors read the ranking, so it has to be the one on the site.
    wrong += [f"{t}: the scores or verdict in {folder} aren't the published ones" for t in sorted({*cases, *panel["companies"]})
              if t not in rescored and (t not in cases or t not in panel["companies"] or any(cases[t][k] != panel["companies"][t][k] for k in ("scores", "verdict")))]
    if wrong:
        sys.exit("\n".join(wrong))
    said = dated(group["said"], panel["advisors"], today())
    changed = [a["name"] for a in said if a not in panel["advisors"]]
    for t in notes:
        panel["companies"][t]["note"] = prints[t]
    if rescored:
        for t in rescored:
            panel["companies"][t] = {**entry(t, cases[t], manager, site_notes), "judged": today()}
            print(f"{t:6}{cases[t]['was']} to {cases[t]['average']}  {cases[t]['scores']}")
        record = track_record()
        earlier = {t: s for r in record["rescored"] if r["judged"] == today() for t, s in r["scores"].items()}  # others scored again today
        record["rescored"] = [r for r in record["rescored"] if r["judged"] != today()] + [{"judged": today(), "scores": {**earlier, **{t: cases[t]["average"] for t in rescored}}}]
        save_record(record)
    path.write_text(json.dumps({**panel, "advisors": said}, indent=1, ensure_ascii=False) + "\n")
    print("Advisors changed:", ", ".join(changed) or "none", "\nNotes changed:", " ".join(notes) or "none")
    print("Notes the manager hasn't checked:", " ".join(u.mark_unchecked()) or "none")


def publish(folder):
    read = lambda f: json.loads((folder / f).read_text())
    people, _, cases = gather(folder)
    if not (folder / "manager.json").exists():
        sys.exit("manager.json is missing: nothing goes live until the manager has checked it.")
    manager, accepted = read("manager.json"), read("accepted.json") if (folder / "accepted.json").exists() else {}
    group = advice(folder, cases)
    if wrong := group["wrong"] + uncleared(manager, {**cases, ADVISORS: group}, accepted):
        sys.exit("\n".join(wrong))
    data, notes = u.site_file("fundamentals"), u.site_file("notes")
    record = track_record()
    record["rounds"] = log(record["rounds"], today(), {t: c["average"] for t, c in cases.items()}, {c["ticker"]: c["score"] for c in data["companies"] if c["ticker"] in cases},
                 [t["ticker"] for t in data["top"]], read("prices.json"))
    out = {t: entry(t, c, manager, notes) for t, c in cases.items()}
    (ROOT / "site/data/panel.json").write_text(json.dumps({
        "judged": today(),
        "judges": [{k: p[k] for k in ("name", "asks")} for p in people], "manager": True, "advisors": group["said"], "companies": out}, indent=1, ensure_ascii=False) + "\n")
    save_record(record)
    for t, c in sorted(cases.items(), key=lambda x: -statistics.mean(x[1]["scores"])):
        print(f"{t:6}{c['average']:.1f}  {c['scores']}")
    print("Notes the manager hasn't checked:", " ".join(u.mark_unchecked()) or "none")
    for t in [*cases, ADVISORS]:
        for x in manager[t].get("couldNotConfirm") or []:
            print(f"Published without confirmation, {t}: {x} Kept because: {accepted[x]}")
    for x in manager.get("_panel", {}).get("biggestProblems", []):
        print("The manager's biggest finding:", x)


if __name__ == "__main__":
    if sys.argv[1:] == ["tracked"]:
        sys.exit(print("SPY", *tracked(track_record()["rounds"])))
    if len(sys.argv) > 3 and sys.argv[1] == "rescore":
        sys.exit(correct(pathlib.Path(sys.argv[2]), sys.argv[3:]))
    if len(sys.argv) != 3 or sys.argv[1] not in ("evidence", "facts", "review", "correct", "publish"):
        sys.exit(__doc__)
    {"evidence": evidence, "facts": write_facts, "review": review, "correct": correct, "publish": publish}[sys.argv[1]](pathlib.Path(sys.argv[2]))
