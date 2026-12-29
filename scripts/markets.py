#!/usr/bin/env python3
"""Work out how each stock market did over a year, in its own currency and in Singapore dollars.

    python3 scripts/markets.py

Reads config/markets.json (closing levels and money flows, each with a date and a link) and
writes site/data/markets.json. Exchange rates come from the free currency-api package on npm,
for the same day as each closing level, and are saved in the config so they can be checked.
"""
import datetime as dt
import io
import json
import pathlib
import tarfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "markets.json"
OUT = ROOT / "site" / "data" / "markets.json"
PACKAGE = "https://registry.npmjs.org/@fawazahmed0/currency-api/-/currency-api-{}.tgz"
NEAR = 5  # days a close may sit from the date it stands for, to allow for holidays


def day(s):
    return dt.date.fromisoformat(s)


def fetch(date, currencies):
    """Singapore dollars for one unit of each currency on that date."""
    d = day(date)
    with urllib.request.urlopen(PACKAGE.format(f"{d.year}.{d.month}.{d.day}"), timeout=60) as r:
        data = r.read()
    # Only one file is read, straight from memory, so nothing in the package is unpacked or run.
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        table = json.load(tar.extractfile("package/v1/currencies/sgd.json"))
    if table["date"] != date:
        raise SystemExit(f"The exchange rates for {date} are dated {table['date']}.")
    return {c: float(f"{1 / table['sgd'][c.lower()]:.6g}") for c in sorted(currencies)}


def needed(config):
    """Which currencies are needed on which dates."""
    want = {}
    for m in config["markets"]:
        for when in ("now", "then"):
            want.setdefault(m[when]["date"], set()).add(m["currency"])
    want.setdefault(config["asOf"], set()).update(f["currency"] for f in config["foreign"])
    return {d: c - {"SGD"} for d, c in want.items()}


def build(config):
    """The page's figures. Stops if a level isn't about a year apart or anything lacks a link."""
    end = day(config["asOf"])
    start = end - dt.timedelta(days=365)
    rate = lambda c, date: 1 if c == "SGD" else config["rates"][date][c]
    markets = []
    for m in config["markets"]:
        now, then = m["now"], m["then"]
        for level, target in ((now, end), (then, start)):
            if abs((day(level["date"]) - target).days) > NEAR:
                raise SystemExit(f"{m['name']}: the close for {level['date']} is too far from {target}.")
        fx = [rate(m["currency"], now["date"]), rate(m["currency"], then["date"])]
        own = now["close"] / then["close"]
        markets.append({**m, "rates": fx,
                        "own": round((own - 1) * 100, 1),
                        "fx": round((fx[0] / fx[1] - 1) * 100, 1),
                        "sgd": round((own * fx[0] / fx[1] - 1) * 100, 1)})
    foreign = []
    for f in config["foreign"]:
        if not 0 <= (end - day(f["through"])).days <= 31:
            raise SystemExit(f"{f['name']}: the flow total runs to {f['through']}, too far from {end}.")
        if f["through"][:4] not in config["period"]:
            raise SystemExit(f"{f['name']}: the flow total isn't {config['period']}.")
        foreign.append({**f, "sgdBillions": round(f["amount"] * rate(f["currency"], config["asOf"]) / 1e9, 1)})
    links = [x["source"] for m in markets for x in (m["now"], m["then"])] + [f["source"] for f in foreign] \
        + [i.get("source") or n.get("source") or "" for n in config["notes"] for i in n["items"]]
    if not all(u.startswith("http") for u in links):
        raise SystemExit("Every figure needs a link.")
    return {"asOf": config["asOf"],
            "markets": sorted(markets, key=lambda m: -m["sgd"]),
            "foreign": sorted(foreign, key=lambda f: -f["sgdBillions"]),
            "period": config["period"], "lead": config["lead"], "notes": config["notes"]}


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def main():
    config = json.loads(CONFIG.read_text())
    before = json.dumps(config["rates"])
    want = needed(config)
    config["rates"] = {d: c for d, c in config["rates"].items() if d in want}
    for date, currencies in sorted(want.items()):
        if currencies - set(config["rates"].get(date, {})):
            config["rates"][date] = fetch(date, currencies)
    if json.dumps(config["rates"]) != before:
        # Only the rates are replaced, so the hand-written part keeps its layout.
        text = CONFIG.read_text()
        head = text[:text.index(' "rates":')]
        CONFIG.write_text(head + ' "rates": ' + json.dumps(config["rates"], indent=1).replace("\n", "\n ") + "\n}\n")
    data = build(config)
    write(OUT, data)
    for m in data["markets"]:
        print(f"{m['name']:<15}{m['own']:+7.1f}%  currency {m['fx']:+5.1f}%  in SGD {m['sgd']:+7.1f}%")


if __name__ == "__main__":
    main()
