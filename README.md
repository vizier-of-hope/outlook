# Outlook

A website that ranks fast-growing US stocks from their SEC filings, gives a read on
your own picks, and suggests others to look at. It has no build step and needs no API keys.

This is research, not financial advice.

## Run it

```bash
python3 -m http.server 8000 --directory site
```

Then open http://localhost:8000.

## What updates by itself, and what doesn't

| Part | Source | Updates |
|---|---|---|
| Sales, margins, scores, ratings, which ideas appear | SEC filings, through `scripts/update.py` | Every weekday, once published |
| Price charts and today's movers | TradingView's embed widgets | Live |
| Research notes, and the prices and targets in them | `site/data/notes.json`, written by hand | Only when edited. A note older than 21 days says so on the page |

Refresh the filings yourself:

```bash
python3 scripts/update.py
```

## Change the list

Edit `config/universe.json`, then run the update script.

- **Add a company:** copy a line and change the ticker, name, theme, exchange and `cik`
  (its SEC number, from [EDGAR company search](https://www.sec.gov/search-filings)).
- **Make it one of your picks:** add `"yourPick": true`.
- **Mark a takeover:** add `beingAcquired`, as on LITE. It is then never suggested as an idea.

The company has to file quarterly reports (10-Q) with the SEC. Most foreign companies don't.

A company without a note still shows its figures. To add one, copy an entry in
`site/data/notes.json` and give every claim a `source`.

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
