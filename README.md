# AAMR: Automated Australian Macroeconomic Report

AAMR is a live report on the Australian economy, built entirely from data published by the Australian Bureau of Statistics (ABS), the Reserve Bank of Australia (RBA) and the Australian Treasury.

**Read the report:** [aamr.stritchhoddle.com](https://aamr.stritchhoddle.com/)

## Purpose

Australia's official statistics are authoritative but scattered. Inflation arrives in one release, jobs in another, the cash rate on a different website and the government's forecasts inside a PDF, each written in its publisher's own technical language. This report gathers them onto a single page, explains in plain words what has just changed, and sets what the RBA and Treasury say about the economy beside what the data actually show.

No figure in the report is written by hand. Every figure, period, date, comparison and chart is computed from the publishers' latest data each time the page is built. Even the inflation target band on the inflation chart is read from the RBA's own words. When a publisher releases something new, the page changes to match, so the report describes the economy as it stands now rather than as it stood when the code was written.

## What the report shows

Each section opens with one or two plain sentences on the latest move, against the period before and a year earlier. The detail follows beneath.

| Section | Contents |
|---|---|
| Summary | The section whose main figure moved most for its own history (a change in unemployment that the ABS's survey cannot tell from none does not lead), one line on each other section, a table of key indicators beside the previous period and a year earlier, and the Australian dollar against the five currencies in the SDR, the IMF's basket of major currencies |
| Compare | Up to three of the report's monthly and quarterly indicators, chosen by the reader from a list sorted by topic or a search, over one, three, five or ten years or their full history, with a readout of each value on hover, tap or the arrow keys, and a data table. Indicators in different units are drawn on separate charts that share the time axis, so no chart has two scales |
| Inflation | Monthly and underlying (trimmed mean) inflation against the RBA's target band, with goods and services prices |
| Jobs and wages | Unemployment, employment, participation, and wages against prices. A change that the ABS's confidence interval cannot tell from none is called little changed |
| Economic growth | GDP, GDP per person, business investment and the household saving ratio |
| Trade and the dollar | Goods trade, the current account, the terms of trade and the Australian dollar, latest day first |
| Commodities | The RBA's Index of Commodity Prices in Australian dollars and SDR, by type, and the largest commodity export. When the RBA's release covers the index's latest month, the headline changes are the figures it states, and a month it calls a preliminary estimate is marked as one. Other changes are calculated from the index levels |
| Interest rates and borrowing | The latest cash rate decision, the year's changes, the gap to underlying inflation, home loan rates, debt growth and new home loans. The decision's date comes from the RBA's statement only when its media release number is the latest decision's, or else from the RBA's meeting schedule. A statement on an earlier decision is not quoted |
| Forecasts | The RBA's forecasts from its latest Statement on Monetary Policy, and Treasury's from the newer of the Budget and the Mid-Year Economic and Fiscal Outlook, as printed. The section opens with the RBA's path for inflation and unemployment, and sets Treasury's beside it for the one quarter both cover. A sentence is written only when the table's own notes say what the figure measures. The rows most readers want are shown, and the rest, with each table's notes, are folded away |
| Coming up | The next release of each ABS publication the report uses and the next RBA decision. The period a release covers is named only when its title states it |
| About | Every source, linked to the address read, with the publisher's own date where the data give one (a release date, an RBA table's publication date, a statement's date or an issue), and otherwise the date it was read, in Sydney time. Sources read only so the tests can check other sources against them are listed apart |

Every chart is drawn separately for desktop and phone screens, gives a readout on hover or tap, and carries its data table.

When the latest attempt to read a source failed (from `checked_at`, `last_ok_at` and `last_error` in `data/manifest.json`), or an ABS release is overdue, the sections built from it and the About panel say so in one line. When a publisher's own service says it is unavailable, the Summary and About say so once, with the date of the copies used. The first run after the service returns reads whatever was released in the meantime, and the line goes.

### Official statements, tested against the data

A section quotes at most one sentence each from the RBA's latest monetary policy statement and Treasury's latest Budget or Mid-Year Economic and Fiscal Outlook, word for word, cited and dated. It takes the first sentence the data contradict, or failing that a judgement the data bear out, or failing that a forecast that states a figure. A sentence the data say nothing about is left out, and so is one that could only match: a cash rate decision, or a figure repeated from the data. So are a publisher's words about its own figures, because checking those against the same figures would test nothing.

| Verdict | Meaning |
|---|---|
| Matches the data | The figure or direction the sentence states agrees with the data |
| The latest data differ | The direction the sentence states disagrees with the data |
| Forecast | The sentence forecasts a period that has not been published |

A claim about the past is tested against the data as they stood when the document was published, and any newer data are reported beside it.

### Definitions from the source

The first use of each technical term in a section opens its definition, quoted from the issuing body's own glossary and linked to it. The card is headed with the words tapped, and says what the publisher calls them when that differs. The glossaries are fetched live with everything else, so each definition is the publisher's current one. A term whose glossary entry cannot be found stops the build rather than appearing with a definition from anywhere else. A definition is the publisher's own sentences, whole: a sentence ends only at a full stop, so a list joined by semicolons stays together, and wherever a sentence of a long entry is left out, an ellipsis shows the cut. A term's words used in another sense, such as "full employment" or the "Monetary Policy Board", open no definition.

### How the biggest move is chosen

The Summary ranks moves by size. A move is small when it is no bigger than the 25th percentile of the series' own earlier moves, and large when it is bigger than the 90th. The thresholds are read from each series' history at every build, so they shift as the data do. Earlier moves of zero are left out, and a series with fewer than eight earlier moves counts every move as moderate.

### What is written in the code

The report contains no figures or dates written by hand. What the code does hold is the wording and the means of reading the sources:

- the sentence patterns in `ausmacro/sentences.py`, each written to hold for any value its series can take
- the plain name of each charted series, in `NAMES` in `ausmacro/report.py`, and of each source, in `config/sources.toml`. The publisher's own name for a series is printed under its chart
- the word lists that file each quote under a section and tie each claim to an indicator, in `ausmacro/quotes.py` and `ausmacro/verdict.py`, and the word patterns that read the changes stated in the RBA's Index of Commodity Prices release, in `ausmacro/data.py`
- the two percentile cut points above
- the phrases in which a defined term's words carry another meaning, in `ausmacro/glossary.py`
- in the report, the units shown beside each budget aggregate
- the notes put beside a period: "preliminary estimate" where the RBA's release says the month's figures are preliminary estimates, and "to 17 December" (for example) for a month the daily data have not finished
- the one source listed in `CROSS_CHECKS` in `ausmacro/report.py`, the ABS's Table 4 workbook, which the tests use to check the Data API's current account and which nothing on the page is built from

## How it stays live

Every hour the repository asks each publisher for its latest data. If nothing has changed, it stops. If anything has, it runs the tests, rebuilds the page and publishes it.

The workflow in `.github/workflows/update.yml` runs at 17 minutes past each hour, on manual dispatch, and on pushes to `main` that change the code, assets, configuration, tests or dependencies. Update runs never overlap, and each starts from the newest `main`. Each run:

1. Installs the dependencies, with the pip cache restored.
2. Fetches every source once with `python -m ausmacro.fetch --strict`. Each address is read once per run. A read waits at most 20 seconds, answers of 4xx are not retried, a host that times out twice in a row is skipped for the rest of the run, and reading stops after 12 minutes so the run always finishes inside its 20-minute limit. Each result is checked against the shape its kind of source should have (`ausmacro/validate.py`) before it is saved: a page that has gone backwards, lost the rows the report reads, come back empty, or is not the expected document is refused. Saved content is checked against the query it was read with, so editing a query in `config/sources.toml` never freezes a source. After reading, `--check-page` builds the page and runs the tests on the new data; if a source's new content would break either, that source alone is held back with its last good copy, everything else publishes, and the page says which source was held back.
3. Stops early on a scheduled run when nothing changed but the check times in the manifest and the page built now is the same as the one published, so text that depends on the date (the heading, upcoming releases, overdue notes) is republished once a day even when no data change.
4. Runs the full test suite with pytest and unittest. A failing test is named in the run's annotations, and nothing is published.
5. Builds `index.html`.
6. Scans the staged changes for credentials and private keys, commits `data/` and `index.html` as the repository's owner, moves the commit onto the newest `main` (rebuilding the page and rerunning the tests if `main` moved), scans again and pushes to `main`. Cloudflare publishes each push to `main` at [aamr.stritchhoddle.com](https://aamr.stritchhoddle.com/), and GitHub Pages serves a copy from the repository root. If `main` changed the same data files during the run, it stops with an error rather than overwrite either.
7. Marks the run as failed if any source could not be read, naming each one in the run's annotations, after publishing whatever did change. The exception is a publisher's temporary outage: a source that answers HTTP 503 and was last read within 14 days is a warning in the annotations and does not fail the run on its own. A source that fails keeps its last good data, so one unavailable publisher never blanks the page, and the page says which read failed.

Pull requests run the tests only.

## How it works

```
config/sources.toml -> ausmacro.fetch -> data/*.json -> ausmacro.data -> ausmacro.report -> index.html
                                         data/manifest.json
```

**Fetch.** `ausmacro.fetch` reads every source in `config/sources.toml` through one HTTP client with retries, parses it, and writes the result to `data/<source_id>.json` only when the parsed content has changed. The data folder therefore changes only when a publisher releases something new, and the repository's history is the record of every earlier version. `data/manifest.json` records, for each source, every address read with the SHA-256 and size of its raw response, the SHA-256 of the parsed content, the time that content last changed, and when the source was last checked, last read successfully the last error, if the latest read failed, and the query it was read with. The raw responses of a source that fails its check are kept in the run's artifact under `failed/`, and the manifest is written after every source, so data and manifest always match.

Some sources are found rather than addressed directly. The RBA's monetary policy statement is followed from its link on the cash rate page, the Statement on Monetary Policy from its RSS feed, the ABS balance of payments workbook from its link on the latest release page, ABS glossaries from the methodology link on each matching release page, Treasury's PDFs from the Budget and MYEFO index pages, and the latest Index of Commodity Prices release from the RBA's commodity prices page. This keeps the report on the current edition of each document without any dated address in the configuration.

**Model.** `ausmacro.data` turns the stored content into named series with their units and bases, and derives the few series that are calculations on published ones, such as the Wage Price Index deflated by the CPI and the end-of-month cash rate target, read from the RBA's daily table F1 up to its latest date (the decisions table fills months before F1 begins). It also reads the changes the RBA's Index of Commodity Prices release states in its own sentences, and uses them in place of the changes calculated from the index levels when the release covers the index's latest month.

**Build.** `ausmacro.report` assembles the page. It writes each section's lead with `ausmacro.sentences`, draws the charts, chooses and tests the official statements, marks defined terms, and inlines `assets/report.css` and `assets/report.js` so the page is a single self-contained file.

| Path | Contents |
|---|---|
| `config/sources.toml` | Every source the report reads: ABS Data API queries, ABS release and methodology pages, the ABS Table 4 balance of payments workbook, RBA statistical tables, the cash rate page and monetary policy statement, the Statement on Monetary Policy and its feed, the RBA board meeting schedule, Treasury Budget and MYEFO documents, the RBA's Index of Commodity Prices releases, and the RBA and ABS glossaries. It holds no figures, periods or dates |
| `config/terms.toml` | Each defined term, how it is written in the text, and the glossary entry that defines it |
| `ausmacro/fetch.py` | Reads each source, saves what changed and maintains the manifest |
| `ausmacro/sources/` | The HTTP client and the parsers for the ABS Data API (SDMX CSV), ABS workbooks, ABS and RBA pages, RBA statistical tables, Treasury documents and forecast tables, and glossaries |
| `ausmacro/data.py` | Series built from `data/` |
| `ausmacro/sentences.py`, `ausmacro/story.py` | The report's sentences and chart titles, and the number, date and move helpers they use |
| `ausmacro/quotes.py`, `ausmacro/verdict.py` | Official sentences filed by section, and the verdict on each |
| `ausmacro/glossary.py` | Definitions from the publishers' glossaries |
| `ausmacro/charts.py`, `ausmacro/charts_m.py` | SVG charts for desktop and phone |
| `ausmacro/compare.py` | The Compare section: every monthly and quarterly series, rounded as the report prints it, carried on the page as JSON for `assets/report.js` to chart |
| `ausmacro/report.py` | Builds `index.html` |
| `assets/` | Stylesheet and script inlined into the page |
| `data/` | The latest parsed content of every source, and the manifest |
| `tests/` | Parser tests against fixtures, and a build of the whole page from `data/` |
| `.github/workflows/update.yml` | The hourly fetch, test, build and publish |

## Running locally

Requires Python 3.12 or later.

```
python -m pip install -r requirements.txt
python -m ausmacro.fetch                  # read every source and save what changed
python -m ausmacro.fetch abs_cpi_monthly  # read only the named sources
python -m ausmacro.report                 # write index.html
```

`python -m ausmacro.fetch --strict` exits with status 1 if any source could not be read. The only dependency outside the standard library is `pypdf`, which reads Treasury's PDFs.

## Testing

```
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m unittest discover -s tests -p "test_*.py"
```

Both runners run the same tests; CI runs both. Tests that need `data/` skip locally when it is missing, and fail in CI.

- `test_pages.py` and `test_forecasts.py` check every parser against fragments of official pages and documents in `tests/fixtures`, with expected values as the publishers print them. Some tests alter a fixture in memory to stand in for a later release, so the parsers are tested against new periods, extra rows and changed layouts.
- `test_registry.py` checks that every source has a handler and a secure address.
- `test_report.py` checks the wording helpers and, when `data/` is present, builds the whole page. It confirms that every term has a definition from its publisher, every quote is cited and dated, every section is present, no missing value reaches the page, and the current account series from the ABS Data API agrees with the ABS's own Table 4 workbook.
- `test_formats.py`, `test_transforms.py`, `test_story.py`, `test_verdict_claims.py`, `test_verdict_rules.py`, `test_report_wording.py` and `test_fetch_handlers.py` check the SDMX-CSV, RBA CSV and ABS workbook parsers, the series calculations, the change words, every verdict rule, the report's sentences and the fetch handlers against small inputs whose answers are worked out by hand, never taken from the code under test.
- `test_fetch.py`, `test_pipeline_sources.py` and `test_pipeline_ci.py` check the manifest's record of each read, the shape check for every kind of source, the read-once cache, timeouts and retries, the glossary parser's bounds, and that no test file stops before its last class.
- `test_r2page_*.py` check glossary definitions against saved ABS glossary entries, the senses in which a term opens its definition, forecast tables on small inputs, chart end labels and the key indicator cards' layout in `assets/report.css`, and run `assets/report.js` under node with a small stand-in for the browser (skipped where node is not installed).
- `test_forecasts_pipeline.py` turns the Treasury fixtures into real PDFs and reads them back through the same extraction the fetcher uses, so the parsers are tested on the text they will see.
- `test_release_cross_checks.py` compares the headline figure each ABS release page states with the Data API series for the same period. It compares only when both are on the same period, so a release hour never blocks publishing, and it requires at least five comparisons when they are.
- `test_sentences.py` checks every sentence pattern and chart title against small inputs, including falls, no change and missing periods. `test_quote_choice.py` checks which official statements are shown.
- `test_page_*.py` check the page's own logic against small inputs with known answers: the commodity figures read from the RBA's release sentences, the decision date and statement reconciliation, the forecast leads, the upcoming-release lines, the notes on failed or overdue reads, publisher dates in About, forecast bases from table notes, and chart and label formatting. With `data/` present they also check that the RBA's table of decisions and its daily table F1 agree on every change date.

- `test_privacy.py` pushes made-up private details to a throwaway repository and checks that each push is refused, and checks every file here.

## Before every push

`tools/privacy_check.py` refuses a push that would publish private information: the owner's name, email address, account or computer name, folder paths, phone numbers, passwords and keys. It also refuses any credit to Claude or a bot, as author, committer or co-author. It searches every version of every file in the new commits, their messages and their authors. The hourly update runs it too. Turn it on once in each copy of the repository:

```
git config core.hooksPath .githooks
```

The author's credit in the About section is allowed, in exactly those words. The check cannot recognise every private fact, such as a street address or something written in ordinary words.

## Adding a source or a term

A source is one entry in `config/sources.toml`. A new kind of source also needs a parser in `ausmacro/sources/` and a handler in `ausmacro/fetch.py`. A defined term is one entry in `config/terms.toml`, pointing at the heading of its entry in a glossary source.

## Data

The data are published by the Australian Bureau of Statistics, the Reserve Bank of Australia and the Australian Treasury, and remain subject to each publisher's copyright and terms of use. The page links every source it reads, beside the sections that use it and in the About panel. This report is independent and is not produced or endorsed by any of these publishers.
