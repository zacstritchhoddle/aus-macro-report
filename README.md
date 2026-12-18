# Australian macro report

Builds a single-page Australian macroeconomic report from official data published by the Australian Bureau of
Statistics (ABS), the Reserve Bank of Australia (RBA), the Bank for International Settlements (BIS) and the
Australian Treasury.

Every figure on the page comes from an archived official source or a calculation on one. Each raw response is
stored unchanged with its fetch time, release vintage and SHA-256 hash, so any number can be traced back to the
file it came from.

The December 2026 edition is in `editions/2026-12/index.html`.

## Requirements

- Python 3.11 or later. The package uses only the standard library.
- Optional: Node.js, for the page interaction tests in `tests/js_harness.mjs`.
- Optional: `puppeteer-core` and `@sparticuz/chromium`, for the screenshot and layout tools in `tools/` and the
  rendered layout test. Set `HEADLESS_DIR` to the directory whose `node_modules` holds them (default `/opt/headless`).
  The test is skipped when they are not installed.

## Usage

```
python3 build_edition.py                      # build the edition from the archive
python3 build_edition.py --fetch              # fetch sources first, then build
python3 -m unittest discover -s tests         # run the tests (pytest also works)
```

`--fetch` covers the ABS Data API queries, ABS release pages, and RBA pages and feeds. The BIS and ABS CSV
series are read from the archive only.

## How it works

The pipeline runs in stages, each depending only on the ones before it:

```
registry -> sources -> archive -> series -> transforms -> checks -> charts -> edition
```

| Path | Contents |
|---|---|
| `config/sources.toml` | Source registry: every API query, release page and RSS feed, with series keys, release dates, update signals and the release calendar |
| `config/glossary.json` | Definitions for technical terms, each with the official page it is drawn from |
| `ausmacro/registry.py` | Reads the registry |
| `ausmacro/sources/` | Fetchers and parsers for the ABS Data API (SDMX), ABS release pages and RBA pages and feeds, with a shared HTTP getter that retries |
| `ausmacro/archive.py` | Stores raw responses unchanged with their provenance. Never overwrites a stored file |
| `ausmacro/series.py` | Reads archived files into clean values |
| `ausmacro/transforms.py` | Pure calculations: real growth, implied population growth, runs and step series |
| `ausmacro/checks.py` | Confidence ranges, quote matching and colour contrast |
| `ausmacro/charts.py`, `ausmacro/charts_m.py` | SVG charts for desktop and phone widths |
| `ausmacro/glossary.py`, `ausmacro/fmt.py` | Glossary popovers and number formatting |
| `ausmacro/sections/` | The borrowing, world and Treasury sections |
| `ausmacro/edition.py` | Assembles the edition page |
| `archive/` | Raw responses, organised by source, release vintage and fetch time |
| `captures/2026-12-16/`, `scripts/import_captures_2026_12_16.py` | Source captures from 16 December 2026 and the script that archived them |
| `tests/` | One test file per module, plus tests of the finished page: figures, chart data, links, interactions and contrast |
| `tools/` | Screenshot and layout measurement scripts for a built edition |

## Data provenance

The archive entries for the December 2026 edition were captured without direct HTTP access to abs.gov.au and
rba.gov.au. Their `meta.json` records the capture method as `fetch_tool_transcript` (a transcript of the page or
API response) or `browser_read`, so they are never mistaken for unmodified HTTP responses. The fetchers in
`ausmacro/sources/` have been tested against sample files. Running `build_edition.py --fetch` on a machine with
direct access archives the raw responses with the method `http`.

Figures from release pages are stored as `facts.txt` files of `key=value` lines read from the page. The RBA
statistical table files (F5, F6, D1 and F11) are not parsed yet, so the borrowing and world sections use the
latest figures published on the release pages.

## Adding a source

Add one entry to `config/sources.toml`. A new publisher also needs a fetcher in `ausmacro/sources/`.
