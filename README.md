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
| Panel verdicts | `site/data/panel.json`, from five AI judges | Only when the panel is run. A company with newer results than its verdict says so |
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

## The panel of judges

The growth score ignores price, debt and cash, so five AI judges also score the top 12 and
the watchlist from 1 to 5 on the whole picture. `config/judges.json` holds each judge's
outlook and the brief they all get.

1. Write or refresh the research notes first. The judges read them, and prices come from them.
2. `python3 scripts/panel.py evidence DIR` gathers the figures from SEC filings into one file.
3. Give each of five separate AI sessions the brief, one outlook and that file. None should
   see another's answer. They write `DIR/judge1.json` to `DIR/judge5.json`.
4. Check their figures and quotes, then sum up each company in one sentence in
   `DIR/verdicts.json`.
5. `python3 scripts/panel.py publish DIR` checks nothing is missing and writes the site's file.

The judges are the same kind of AI reading the same evidence, so agreement isn't proof. Their
scores haven't been tested against share returns.

## Scoring

The weights and limits are at the top of the scoring section in `scripts/update.py`, and
the page's Method section explains them. If you change one, change the other.

The growth score describes the business, not the stock. In a test on a random sample of US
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
