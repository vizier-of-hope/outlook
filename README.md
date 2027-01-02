# Outlook

A website that scans US-listed companies' SEC filings each weekday and features the
fastest growers, alongside your own watchlist. Seven AI judges rank about 30 of them on the
whole picture. It has no build step and needs no API keys.

This is research, not financial advice.

## Run it

```bash
python3 -m http.server 8000 --directory site
```

Then open http://localhost:8000.

## What updates by itself, and what doesn't

| Part | Source | Updates |
|---|---|---|
| Fastest growers, industry trends, growth scores, cash and debt, and who joined or left | SEC filings, through `scripts/update.py` | Every weekday |
| Price charts and today's movers | TradingView's embed widgets | Live |
| Best overall, the panel's verdicts and the advisors | `site/data/panel.json`, from seven AI judges and four AI advisors | Only when the panel is run. A company with newer results than its verdict says so |
| World markets: one-year returns and money flows | `config/markets.json`, written by hand, through `scripts/markets.py` | Only when edited and run. Figures older than 21 days say so on the page |
| Live prices of country funds, and exchange rates to Singapore dollars | TradingView's embed widget | Live |
| Track record | `site/data/record.json`: every panel score and share price, one entry per review | Only when the panel is run |
| Each day's top 12 | `site/data/history.json` | Every weekday, on the live site |
| Research notes, and the prices and targets in them | `site/data/notes.json`, written by hand | Only when edited. A note older than 21 days says so on the page |

Run the scan yourself (about three minutes, paced to stay inside SEC's limits):

```bash
python3 scripts/update.py
```

The workflow can't write to this repository, so new days of `history.json` live only on the
published site. Every run copies them forward first, and stops if it can't read them. Commit
the file now and then as a backup: `python3 scripts/update.py --history-only` fetches it.
The live copy wins over this one, except for a day marked `corrected`. January 1, 2027 is marked:
a bug dropped companies with odd financial years, so its list was restored from the days around it.

## Change what it follows

Edit `config/watchlist.json`, then run the update script.

- **Follow a company:** add its ticker, name and `cik` (its SEC number, from
  [EDGAR company search](https://www.sec.gov/search-filings)) to `watchlist`.
- **Leave a company out:** add it to `leaveOut`. Most companies being bought are found from
  their filings and left out automatically. All-stock deals often have to be added by hand.
- **Bring back a buyer:** each scan prints the companies it left out for a deal. If one is
  the buyer, not the target, add it to `buyers`.
- **Fix a name or an industry:** use `names` (by ticker) or `industryFixes` (by `cik`).
- **A cash or debt figure leaves something out:** SEC's data feed skips lines that a company
  labels in its own way, such as deposits on planes. Copy the figure from the filing into
  `config/ownlabels.json`, with links. It counts only for the quarter it was read from. After
  a newer filing the company's details say what's missing, and the scan prints which companies
  need new figures.
- **A live chart says "Invalid Symbol":** the company is probably on NYSE American. Add its
  ticker to `nyseAmerican`.

The scan's limits (`MIN_GROWTH`, `MIN_REVENUE`, `TOP` and so on) are in `scripts/update.py`.
`config/industries.json` stores each company's industry code so the scan doesn't have to
look up thousands of them every day. The script adds new companies to it.

A company without a research note shows points worked out from its filings. To add a note,
copy an entry in `site/data/notes.json` and give every claim a `source`.

## The panel of judges

The growth score ignores price, debt and cash, so seven AI judges also score about 30
companies from 1 to 5 on the whole picture: the top 12, the next best growth scores (`POOL`
in `scripts/update.py`) and the watchlist. `config/judges.json` holds each judge's outlook
and the brief they all get.

1. Write or refresh the research notes first, one for every company in `judged` and
   `yourPicks` in `site/data/fundamentals.json`. Take all prices from the same day's close.
2. `python3 scripts/panel.py evidence DIR` gathers the figures from SEC filings into one file.
3. Give each of seven separate AI sessions the brief, one outlook and that file. None should
   see another's answer. They write `DIR/judge1.json` to `DIR/judge7.json`.
4. Check their figures and quotes, then sum up each company in one sentence in
   `DIR/verdicts.json`.
5. Run `python3 scripts/panel.py facts DIR` and give each of four more separate AI sessions the
   resulting `DIR/facts.json`, with the brief and one outlook from `advisors` in
   `config/judges.json`. They write `DIR/advisor1.json` to `DIR/advisor4.json`. Each critiques
   the ranking at one level and doesn't score: the investment advisor at the micro level (the
   companies), the financial advisor at the technical level (the share prices), the wealth
   manager at the macro level (the economy) and the virtual family office at the structure
   level (ownership, tax and law).
   Before running `facts`, bring `config/levels.json` up to date: the economy, who controls the
   votes, and each ranked company's 12-month price range and its 50-day and 200-day averages,
   all with a date and a link. The script stops if a price range is over 21 days old, or if a
   company with more than one kind of share is missing. A high or low set about a year ago may
   just have dropped out of the 12 months, so check ranges on the day. Check that the money and
   tax rules in `config/judges.json` are still right too. Advisors can only link to pages in the
   facts they were given.
6. Put that day's closing prices in `DIR/prices.json`, for SPY (a fund that tracks the S&P 500)
   and every company ever judged: `python3 scripts/panel.py tracked` lists them. The top of
   `scripts/panel.py` shows the format, including splits and companies that were bought.
7. `python3 scripts/panel.py review DIR` gathers everything into `DIR/review.json` for the
   manager. It first asks for a reason, in `DIR/why.json`, for any score that moved by 0.4 or
   more. The manager is one more separate AI session, using the `manager` brief in
   `config/judges.json`. It checks the notes, targets, verdicts and judges' answers against the
   filings and their sources, and writes `DIR/manager.json`. It doesn't score companies or change a score. If a judge
   misread a fact and it mattered, that judge scores the company again. If the evidence itself
   was wrong or incomplete, all seven do, from one identical message.
8. Fix what it found, run `review` again and have the manager check the changes, until it has
   cleared every company.
9. `python3 scripts/panel.py publish DIR` writes the panel and the track record. It stops if the
   manager hasn't cleared a company, or if anything the manager saw changed afterwards: text,
   links, prices, targets, scores or filed figures. If the manager couldn't confirm a claim,
   drop it, or say in `DIR/accepted.json` why it stays.

To correct something between reviews, work in a copy of the last `DIR`. For a note, edit
`site/data/notes.json`. For an advisor, update `config/levels.json` and have that advisor rewrite
its own answer. Run `review` and have the manager check what changed, then run
`python3 scripts/panel.py correct DIR` instead of `publish`. It changes only the notes and
advisors. The scores and the track record stay as they are.

If a correction could change what the judges think, have all seven score those companies again.
Run `evidence` in a new folder, copy only those companies' entries into the working copy, and
send every judge the same message without suggesting a score. Update their entries in
`judge1.json` to `judge7.json`, `verdicts.json` and `why.json`, and have the manager check them.
Then run `python3 scripts/panel.py rescore DIR TICKER TICKER`, naming those companies. The page
shows the new scores with their date. The track record keeps testing the first ones.

You can still edit a note at any time. Until the manager has checked it, the company's details
say so. The same goes for notes on companies outside the panel.

The judges and the manager are the same kind of AI, so agreement isn't proof. Their
scores haven't been tested against share returns. The track record is there to test them, and
needs a year or more. Adding or removing a judge makes new scores harder to compare with old
ones. Don't change past entries or drop companies that did badly.

## World markets

`config/markets.json` holds each market's latest closing level and the one about a year earlier,
what foreign investors have bought and sold this year, and notes on recent flows. Each has a date
and a link.

1. Set `asOf` to the last trading day, and update both closes for every market, all from the same
   day where markets were open. Use final closes, not midday readings, and check each against a
   second source. Leave out indexes that count dividends, such as Germany's DAX.
2. Update `foreign`, `lead`, `notes` and `period`. Totals count one calendar year. In January, show
   the finished year ("over all of 2026"), and start the new one in February. Amounts are in the market's own currency (1 lakh crore rupees is 1 trillion).
3. Run `python3 scripts/markets.py`. It gets exchange rates for each date from the free
   `currency-api` package, works out the returns in Singapore dollars and writes
   `site/data/markets.json`. It stops if two closes aren't about a year apart, a flow total is over
   a month old, or a link is missing. Check two or three rates against another source.

To add a market, add it to `markets`, and add a US-listed fund that follows it to `FUNDS` in `site/app.js`
for the live prices.

## Sector map

`sector-map/sector-map.html` is a separate program, not part of the site. Open it in a browser: it
shows a daily trend status for 36 US sector funds, worked out from their 20-, 50- and 200-day
averages, in English or Chinese. "Update prices" fetches closing prices with your own free Twelve Data key, which stays in that
browser. After that it updates itself after each US trading day, whenever the page is open. Don't commit a copy with prices in it: they are for personal use, and this repository is public.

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
