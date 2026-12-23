# Outlook

A website that scans US-listed companies' SEC filings each weekday and features the
fastest growers, alongside your own watchlist. It has no build step and needs no API keys.

This is research, not financial advice.

## Run it

```bash
python3 -m http.server 8000 --directory site
```

Then open http://localhost:8000.

## What updates by itself, and what doesn't

| Part | Source | Updates |
|---|---|---|
| The top 12, industry trends, scores, and the points for and against | SEC filings, through `scripts/update.py` | Every weekday |
| Price charts and today's movers | TradingView's embed widgets | Live |
| Research notes, and the prices and targets in them | `site/data/notes.json`, written by hand | Only when edited. A note older than 21 days says so on the page |

Run the scan yourself (about three minutes, paced to stay inside SEC's limits):

```bash
python3 scripts/update.py
```

## Change what it follows

Edit `config/watchlist.json`, then run the update script.

- **Follow a company:** add its ticker, name and `cik` (its SEC number, from
  [EDGAR company search](https://www.sec.gov/search-filings)) to `watchlist`.
- **Leave a company out:** add it to `leaveOut`. Most companies being bought are found from
  their filings and left out automatically. All-stock deals often have to be added by hand.
- **Bring back a buyer:** each scan prints the companies it left out for a deal. If one is
  the buyer, not the target, add it to `buyers`.
- **Fix a name or an industry:** use `names` (by ticker) or `industryFixes` (by `cik`).
- **A live chart says "Invalid Symbol":** the company is probably on NYSE American. Add its
  ticker to `nyseAmerican`.

The scan's limits (`MIN_GROWTH`, `MIN_REVENUE`, `TOP` and so on) are in `scripts/update.py`.
`config/industries.json` stores each company's industry code so the scan doesn't have to
look up thousands of them every day. The script adds new companies to it.

A company without a research note shows points worked out from its filings. To add a note,
copy an entry in `site/data/notes.json` and give every claim a `source`.

## Scoring

The weights and limits are at the top of the scoring section in `scripts/update.py`, and
the page's Method section explains them. If you change one, change the other.

The score describes the business, not the stock. In a test on a random sample of US
companies from 2011 to 2026, higher scores didn't go with better share returns. The Method
section says what was found and what the test leaves out.

```bash
python3 -m unittest discover -s tests
```

## Publish it

`.github/workflows/site.yml` publishes to GitHub Pages from `main` and refreshes the
filings each weekday. Turn it on once under Settings, Pages, Source: GitHub Actions.

SEC asks automated clients to say who they are. The script sends a generic name. To add
contact details, set a repository variable called `SEC_USER_AGENT`.
