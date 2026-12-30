"""Parsers for official forecasts: Treasury budget documents and the RBA Statement on Monetary Policy.

Every function here is pure. It takes text already downloaded and returns values, and raises ValueError
naming what is missing when a document does not hold what it should.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

PAGE_BREAK = "=== page break ==="

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")
_MONTH_NUMBER = {m: i for i, m in enumerate(MONTHS, 1)} | {m[:3]: i for i, m in enumerate(MONTHS, 1)}
_MONTH_WORD = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"

_DASHES = "-\u2013\u2212"
_UNICODE_FRACTIONS = {"\u00bc": Fraction(1, 4), "\u00bd": Fraction(1, 2), "\u00be": Fraction(3, 4)}
_FISCAL_YEAR = re.compile(r"\b(\d{4})\s?[-\u2013]\s?(\d{2})\b")
# Marks for a value not shown; Treasury prints "*" where "Data are not available".
_MISSING = {"-", "\u2013", "\u2014", "na", "n.a.", "..", "nfp", "\u2026", "*"}

_TREASURY_ITEMS = {
    "real gdp": "real_gdp",
    "real gross domestic product": "real_gdp",
    "nominal gdp": "nominal_gdp",
    "nominal gross domestic product": "nominal_gdp",
    "employment": "employment",
    "unemployment rate": "unemployment_rate",
    "participation rate": "participation_rate",
    "consumer price index": "cpi",
    "wage price index": "wpi",
    "household consumption": "household_consumption",
    "dwelling investment": "dwelling_investment",
    "total business investment": "business_investment",
    "business investment": "business_investment",
    "private final demand": "private_final_demand",
    "public final demand": "public_final_demand",
    "gross national expenditure": "gross_national_expenditure",
    "exports of goods and services": "exports",
    "imports of goods and services": "imports",
    "terms of trade": "terms_of_trade",
}
_TREASURY_REQUIRED = ("real_gdp", "cpi", "wpi", "unemployment_rate")
_AGGREGATES = {
    "underlying cash balance": "underlying_cash_balance",
    "net debt": "net_debt",
    "gross debt": "gross_debt",
}
_AGGREGATES_REQUIRED = ("underlying_cash_balance", "net_debt")

_SMP_ITEMS = {
    "gross domestic product": "gdp_growth",
    "household consumption": "household_consumption",
    "dwelling investment": "dwelling_investment",
    "business investment": "business_investment",
    "public demand": "public_demand",
    "gross national expenditure": "gross_national_expenditure",
    "major trading partner gdp": "trading_partner_gdp",
    "imports": "imports",
    "exports": "exports",
    "terms of trade": "terms_of_trade",
    "employment": "employment",
    "unemployment rate": "unemployment_rate",
    "hours-based underutilisation rate": "underutilisation_rate",
    "wage price index": "wpi",
    "nominal average earnings per hour": "average_earnings_per_hour",
    "real household disposable income": "real_household_disposable_income",
    "consumer price index": "cpi",
    "trimmed mean inflation": "trimmed_mean",
    "cash rate": "cash_rate",
    "trade-weighted index": "twi",
    "brent crude oil price": "brent_oil_price",
    "estimated resident population": "population_growth",
    "labour productivity": "labour_productivity",
    "household savings rate": "household_saving_ratio",
    "real wage price index": "real_wpi",
    "real average earnings per hour": "real_average_earnings_per_hour",
}
_SMP_REQUIRED = ("gdp_growth", "unemployment_rate", "cpi", "trimmed_mean")
_QUARTER_OF_MONTH = {3: 1, 6: 2, 9: 3, 12: 4}


@dataclass(frozen=True)
class TreasuryForecasts:
    """economic {(item, "2026-27"): %}, aggregates {(measure, "2026-27"): $b or % of GDP}, published date or None."""

    economic: dict[tuple[str, str], float]
    aggregates: dict[tuple[str, str], float]
    published: str | None = None
    outcome_years: tuple[str, ...] = field(default=())
    labels: dict[str, str] = field(default_factory=dict)
    # Each table's notes as printed under it ("a) Real GDP and nominal GDP are percentage change on preceding year.
    # Employment, ... are through-the-year growth to the June quarter. ..."), keyed "economic" and "aggregates".
    notes: dict[str, list[str]] = field(default_factory=dict)
    # Each value's text as printed ("1 1/2", "1,026.0"), keyed as in economic and aggregates.
    as_printed: dict[tuple[str, str], str] = field(default_factory=dict)
    # Economic rows in the order the tables print them.
    rows: tuple[str, ...] = field(default=())
    # "myefo" or "budget", read from the document's running headers; None when they do not say.
    document: str | None = None


@dataclass(frozen=True)
class SmpForecasts:
    """values {(item, "2026-Q4"): float}, issue "YYYY-MM", and what the table shades as historical data.

    The table shades each cell ("Shading indicates historical data"), so a column can hold published data for some
    rows and forecasts for others. actual_cells holds every shaded cell as (item, period); actual_periods only the
    periods in which every cell that holds a value is shaded."""

    values: dict[tuple[str, str], float]
    issue: str
    actual_periods: tuple[str, ...] = field(default=())
    labels: dict[str, str] = field(default_factory=dict)
    # The table's subtitle ("Percentage change through the four quarters to quarter shown, unless otherwise
    # specified"), without footnote markers; "" when the page prints none.
    subtitle: str = ""
    # The subtitle (when printed) followed by the table's footnotes, each as printed.
    notes: list[str] = field(default_factory=list)
    # Row keys in the order the table prints them, and the section heading each row sits under ("Activity").
    rows: tuple[str, ...] = field(default=())
    sections: dict[str, str] = field(default_factory=dict)
    # Each value's text as printed ("\u22122.8"), keyed as in values.
    as_printed: dict[tuple[str, str], str] = field(default_factory=dict)
    # The shaded cells, as (item, period), in the order the table prints them.
    actual_cells: tuple[tuple[str, str], ...] = field(default=())


# Numbers


def _fraction_value(token: str) -> Fraction | None:
    """The value of a number as Treasury prints it (1,026.0, -0.8, 3/4, 1¾) or None."""
    sign = -1 if token[:1] in _DASHES else 1
    body = token[1:] if sign < 0 else token
    if body and body[-1] in _UNICODE_FRACTIONS:
        whole = body[:-1]
        if whole and not whole.isdigit():
            return None
        return sign * (int(whole or 0) + _UNICODE_FRACTIONS[body[-1]])
    if re.fullmatch(r"\d+/\d+", body):
        num, den = body.split("/")
        return sign * Fraction(int(num), int(den)) if int(den) else None
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", body):
        return sign * Fraction(body.replace(",", ""))
    return None


_FRACTION_TOKEN = re.compile(r"\d+/\d+|[\u00bc\u00bd\u00be]")


def _parse_cells(text: str, expected: int | None = None) -> list[tuple[float | None, str]] | None:
    """The cells of a table row as (value, text as printed). A whole number followed by an unsigned fraction is
    always one mixed number ("1 3/4" is 1.75): a pair is never split to make up a cell count. Missing cells printed
    as a dash or "na" are (None, text). With expected set, the row must hold exactly that many cells. Returns None
    when the text is not a row of numbers or the count differs.
    """
    tokens = text.split()
    if not tokens:
        return None
    cells: list[tuple[Fraction | None, str]] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.lower() in _MISSING:
            cells.append((None, tok))
            i += 1
            continue
        value = _fraction_value(tok)
        if value is None:
            return None
        if tok.lstrip(_DASHES).isdigit() and i + 1 < len(tokens) and _FRACTION_TOKEN.fullmatch(tokens[i + 1]):
            frac = _fraction_value(tokens[i + 1])
            if frac is None:
                return None
            sign = -1 if tok[:1] in _DASHES else 1
            cells.append((sign * (abs(value) + frac), f"{tok} {tokens[i + 1]}"))
            i += 2
            continue
        cells.append((value, tok))
        i += 1
    if expected is not None and len(cells) != expected:
        return None
    return [(None if v is None else float(v), t) for v, t in cells]


def _parse_values(text: str, expected: int | None = None) -> list[float | None] | None:
    """The values of _parse_cells."""
    cells = _parse_cells(text, expected)
    return None if cells is None else [v for v, _ in cells]


_ROW = re.compile(r"^(?P<label>[A-Za-z][^\n]*?)\s+(?P<rest>[" + _DASHES + r"]?[\d\u00bc\u00bd\u00be].*?|na\b.*?)\s*$")


def _split_row(line: str) -> tuple[str, str] | None:
    """A table row split into its label and the text holding its numbers, or None."""
    # Runs of spaces are closed up first: the pattern would try every way to divide a long one.
    m = _ROW.match(" ".join(line.split()))
    if not m:
        return None
    return m.group("label").strip(), m.group("rest")


def _label_key(label: str) -> str:
    """A row label lowered with footnote markers and bracketed notes removed."""
    text = html.unescape(label).replace("\u00a0", " ")
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"[^\w\s\-$%]", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _label_key(label)).strip("_")


def _fiscal_years(line: str) -> list[str]:
    return [f"{a}-{b}" for a, b in _FISCAL_YEAR.findall(line)]


# Treasury documents


_FURNITURE = (
    re.compile(r"^\|"),
    re.compile(r"\|$"),
    re.compile(r"\|\s*Page\s+[\divxlc]+$", re.I),
    re.compile(r"^Page\s+[\divxlc]+(\s*\|.*)?$", re.I),
    re.compile(r"\.{6,}"),
    re.compile(r"^continued (on|from) (next|previous) page$", re.I),
)
_BODY_PAGE = re.compile(r"(\|\s*Page\s+\d+\s*$)|(^\s*Page\s+\d+\s*\|)", re.M)
_TABLE_CAPTION = re.compile(r"^(Table|Chart|Figure)\s+[A-Z]?\d+(\.\d+)*[:.]?\s", re.I)
# A table note starts with a letter or roman numeral marker ("a) ", "(b) ", "iv) "), "*" ("* Housing Australia ...",
# "*Data are not available."), "Source:" or "Note:".
_NOTE_START = re.compile(r"^(\(?(?:[a-z]|[ivx]{1,4})\)\s|\*|(Sources?|Notes?)\s*:)", re.I)
_LETTERED = re.compile(r"^\(?(?:[a-z]|[ivx]{1,4})\)\s", re.I)
_SENTENCE_END = re.compile(r"[.!?:][\"'\u2019\u201d)]*$")
# A note runs on past a line ending in a colon ("Source: ABS Australian National Accounts:").
_NOTE_END = re.compile(r"[.!?][\"'\u2019\u201d)]*$")
_NOTE_LOOKAHEAD = 12


def _pages(text: str) -> list[list[str]]:
    """The lines of each page. fetch._pdf_text puts PAGE_BREAK between the pages of a PDF."""
    return [page.splitlines() for page in re.split(r"\n?" + re.escape(PAGE_BREAK) + r"\n?", text)]


def _is_furniture(line: str) -> bool:
    s = line.strip()
    return any(p.search(s) for p in _FURNITURE)


def _body_start(pages: list[list[str]]) -> int | None:
    """Index of the first page carrying an Arabic page number, which ends the cover and contents; None when no page
    carries one."""
    for i, page in enumerate(pages):
        if _BODY_PAGE.search("\n".join(line.strip() for line in page)):
            return i
    return None


def _cover(pages: list[list[str]], body: int | None) -> list[list[str]]:
    """The pages before the first numbered page; the first two pages when no page is numbered."""
    return pages[:body] if body is not None else pages[:2]


def _more_notes_follow(lines: list[str], start: int) -> int | None:
    """Where unmarked lines after a finished note are more of that note ("h) Key assumptions were set ... April
    2026." then "Spot prices ... are assumed ..." then "i) Net overseas migration ..."): the index of the next
    note start when one follows within a few lines with no caption or page break between, else None."""
    for j in range(start, min(len(lines), start + _NOTE_LOOKAHEAD)):
        s = lines[j].replace("\u00a0", " ").strip()
        if s == PAGE_BREAK or _TABLE_CAPTION.match(s):
            return None
        if s and not _is_furniture(s) and _NOTE_START.match(s):
            return j
    return None


def _note_lines(lines: list[str], start: int) -> list[str]:
    """The notes under a table, from the line where its first note starts, each note joined to one line. A note
    runs on over following lines until it ends a sentence, and over further unmarked lines when another note
    follows them; the notes end at the first line after a finished note that is neither."""
    notes: list[str] = []
    current: str | None = None
    j = start
    end = min(len(lines), start + 60)
    while j < end:
        s = lines[j].replace("\u00a0", " ").strip()
        if s == PAGE_BREAK or _TABLE_CAPTION.match(s):
            break
        if not s or _is_furniture(s):
            j += 1
            continue
        if _NOTE_START.match(s):
            if current is not None:
                notes.append(current)
            current = s
        elif current is not None and (not _NOTE_END.search(current) or _more_notes_follow(lines, j) is not None):
            current += " " + s
        else:
            break
        j += 1
    if current is not None:
        notes.append(current)
    return [re.sub(r"\s+", " ", n).strip() for n in notes]


@dataclass
class _Table:
    caption: str
    lines: list[str]
    notes: list[str]


def _tables(lines: list[str], caption: re.Pattern[str]) -> list[_Table]:
    """For each caption match, the lines after it up to its notes, with page furniture removed, and its notes."""
    tables = []
    for i, line in enumerate(lines):
        if not caption.search(line.strip()):
            continue
        block: list[str] = []
        notes: list[str] = []
        for j in range(i + 1, min(len(lines), i + 61)):
            s = lines[j].strip()
            if s == PAGE_BREAK or _is_furniture(s):
                continue
            if _TABLE_CAPTION.match(s):
                break
            if _NOTE_START.match(s):
                notes = _note_lines(lines, j)
                break
            block.append(lines[j])
        tables.append(_Table(line.strip(), block, notes))
    return tables


def row_label(label: str) -> str:
    """A row label as the publisher prints it, without footnote markers such as "(c)"."""
    text = html.unescape(label).replace("\u00a0", " ")
    text = re.sub(r"\(\s*[a-z]\s*\)", " ", text)
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip()


def _outcome_columns(years: list[str], rows: list[list[tuple[float | None, str]]]) -> tuple[str, ...]:
    """The years under the table's outcome heading. Treasury prints an outcome to one decimal place and a forecast
    as a whole number or quarter fraction, so the outcome columns are the leading columns whose every printed value
    has a decimal point. Raises when that does not single out a leading run of columns."""
    decimal = []
    for c in range(len(years)):
        texts = [cells[c][1] for cells in rows if cells[c][0] is not None]
        decimal.append(bool(texts) and all("." in t for t in texts))
    n = 0
    while n < len(years) and decimal[n]:
        n += 1
    if n == 0 or n == len(years) or any(decimal[n:]):
        raise ValueError("Treasury economic table heads some columns as outcomes, but the printed values do not show "
                         f"which of {', '.join(years)} they are")
    return tuple(years[:n])


def _economic_table(block: list[str], known_only: bool, labels: dict[str, str],
                    printed: dict[tuple[str, str], str], order: list[str],
                    outcomes: bool = False) -> tuple[dict[tuple[str, str], float], tuple[str, ...]]:
    """Values of a table of forecasts by financial year. A row label printed twice raises, rather than one row
    silently replacing the other. So does a row the report knows with more or fewer values than there are years: a
    forecast of 1 beside one of 3/4 reads as a single 1 3/4, and which cells were merged can't be told from the text."""
    years: list[str] = []
    outcome_heading = False
    values: dict[tuple[str, str], float] = {}
    seen: set[str] = set()
    rows: list[list[tuple[float | None, str]]] = []
    for line in block:
        if not years:
            if re.search(r"\b(outcomes?|actuals?)\b", line, re.I):
                outcome_heading = True
            found = _fiscal_years(line)
            if len(found) >= 2:
                years = found
            continue
        row = _split_row(line)
        if not row:
            continue
        label, rest = row
        key = _TREASURY_ITEMS.get(_label_key(label))
        if key is None:
            if known_only:
                continue
            key = _slug(label)
        cells = _parse_cells(rest)
        if cells is None or not key:
            continue
        if len(cells) != len(years):
            if _label_key(label) in _TREASURY_ITEMS:
                raise ValueError(f"Treasury table's row '{row_label(label)}' has {len(cells)} values for "
                                 f"{len(years)} years ({rest})")
            continue
        if key in seen:
            raise ValueError(f"Treasury table prints the row '{row_label(label)}' twice")
        seen.add(key)
        rows.append(cells)
        labels.setdefault(key, row_label(label))
        if key not in order:
            order.append(key)
        for year, (number, text) in zip(years, cells):
            if number is not None:
                values[(key, year)] = number
                printed.setdefault((key, year), text)
    outcome = _outcome_columns(years, rows) if outcomes and outcome_heading and years and rows else ()
    return values, outcome


def _document_kind(lines: list[str]) -> str | None:
    """"myefo" or "budget", from the running headers and footers that name the document on each page."""
    counts = {"myefo": 0, "budget": 0}
    for line in lines:
        s = line.strip()
        if "|" not in s:
            continue
        if re.search(r"Mid-Year Economic and Fiscal Outlook", s, re.I):
            counts["myefo"] += 1
        elif re.search(r"Budget Paper No\.?\s*\d|Budget Strategy and Outlook", s, re.I):
            counts["budget"] += 1
    if counts["myefo"] == counts["budget"]:
        return None
    return max(counts, key=counts.get)


def _decimals(text: str) -> int:
    m = re.search(r"\.(\d+)$", text.strip())
    return len(m.group(1)) if m else 0


def _check_gdp_implied(out: dict[tuple[str, str], float], printed: dict[tuple[str, str], str]) -> None:
    """Each measure's $ billion and per cent of GDP imply the year's nominal GDP. Within the rounding of the printed
    values those must agree across measures; when they do not, a value has been read into the wrong column."""
    spans: dict[str, list[tuple[float, float, str]]] = {}
    for (key, year), bn in out.items():
        if not key.endswith("_bn"):
            continue
        measure = key[:-3]
        pct = out.get((f"{measure}_pct_gdp", year))
        if pct is None:
            continue
        half_bn = 0.5 * 10 ** -_decimals(printed.get((key, year), ""))
        half_pct = 0.5 * 10 ** -_decimals(printed.get((f"{measure}_pct_gdp", year), ""))
        if abs(pct) <= half_pct or abs(bn) <= half_bn:
            continue
        if (bn < 0) != (pct < 0):
            raise ValueError(f"Treasury budget aggregates: {measure} for {year} is {bn} $b but {pct} per cent of GDP")
        low = (abs(bn) - half_bn) / (abs(pct) + half_pct) * 100
        high = (abs(bn) + half_bn) / (abs(pct) - half_pct) * 100
        spans.setdefault(year, []).append((low, high, measure))
    for year, found in spans.items():
        if max(low for low, _, _ in found) > min(high for _, high, _ in found):
            raise ValueError(f"Treasury budget aggregates for {year} do not agree on nominal GDP "
                             f"({', '.join(m for _, _, m in found)}): a value may sit in the wrong column")


def _aggregates_table(block: list[str], labels: dict[str, str], document: str | None,
                      printed: dict[tuple[str, str], str]) -> dict[tuple[str, str], float]:
    """Budget aggregates in either layout: $b and % GDP side by side, or a "Per cent of GDP" row under each $b row.

    In the side-by-side layout each measure may have sub-rows naming the document they come from ("MYEFO",
    "Budget"); the sub-row naming this document is read, and the table raises when none or several do. A measure
    or sub-row printed twice raises. A row with more values than the header has columns raises.
    """
    years: list[str] = []
    extra_columns = 0
    paired = False
    section: str | None = None
    rows: dict[str, dict[str, list[tuple[float | None, str]]]] = {}
    closed: set[str] = set()

    for line in block:
        s = line.strip()
        if not s:
            continue
        if not years:
            run: list[str] = []
            tokens = s.split()
            for n, tok in enumerate(tokens):
                fy = _fiscal_years(tok)
                if not fy:
                    if run:
                        extra_columns = len(tokens) - n
                        break
                    continue
                run.append(fy[0])
            if len(run) >= 2:
                years = run
            else:
                extra_columns = 0
            continue
        if "%" in s and "GDP" in s and not re.search(r"\d", s.replace("%", "")):
            paired = True
            continue
        row = _split_row(s)
        label, rest = row if row else (s, "")
        key = _label_key(label)
        measure = next((m for name, m in _AGGREGATES.items() if key == name), None)
        cells = _parse_cells(rest) if rest else None
        if measure is not None:
            if measure in rows:
                raise ValueError(f"Treasury budget aggregates print the row '{row_label(label)}' twice")
            labels.setdefault(measure, row_label(label))
            rows[measure] = {}
            section = measure
            if cells is not None:
                rows[measure][""] = cells
            continue
        if cells is None:
            if not rest:
                section = None  # a heading for a measure not read here
            continue
        if section is None or section in closed:
            continue
        if not paired and key != "per cent of gdp":
            section = None  # a $b row for a measure not read here
            continue
        sub = "per cent of gdp" if not paired else key
        if sub in rows[section]:
            raise ValueError(f"Treasury budget aggregates print the row '{row_label(label)}' twice under "
                             f"{labels.get(section, section)}")
        rows[section][sub] = cells
        if not paired:
            closed.add(section)

    out: dict[tuple[str, str], float] = {}

    def store(measure: str, cells: list[tuple[float | None, str]], unit: str) -> None:
        for year, (number, text) in zip(years, cells):
            if number is not None:
                out[(f"{measure}_{unit}", year)] = number
                printed[(f"{measure}_{unit}", year)] = text

    def check_count(measure: str, cells: list[tuple[float | None, str]], per_column: int) -> bool:
        if len(cells) < per_column * len(years):
            return False
        if len(cells) > per_column * (len(years) + extra_columns):
            raise ValueError(f"Treasury budget aggregates: a {labels.get(measure, measure)} row holds {len(cells)} "
                             f"values, more than the {len(years) + extra_columns} columns the table heads")
        return True

    for measure, subs in rows.items():
        if paired:
            labelled = {k: v for k, v in subs.items() if k}
            if not labelled:
                cells = subs.get("")
            else:
                token = {"myefo": "myefo", "budget": "budget"}.get(document or "")
                matches = [k for k in labelled if token and token in k.split()]
                if len(matches) != 1:
                    raise ValueError(f"Treasury budget aggregates: no single {labels.get(measure, measure)} row "
                                     f"names this document ({document or 'unknown'}); rows: {', '.join(labelled)}")
                cells = labelled[matches[0]]
            if cells is None or not check_count(measure, cells, 2):
                continue
            store(measure, cells[0:2 * len(years):2], "bn")
            store(measure, cells[1:2 * len(years):2], "pct_gdp")
        else:
            for sub, unit in (("", "bn"), ("per cent of gdp", "pct_gdp")):
                cells = subs.get(sub)
                if cells is not None and check_count(measure, cells, 1):
                    store(measure, cells[:len(years)], unit)
    _check_gdp_implied(out, printed)
    return out


def _publication_date(pages: list[list[str]], body: int | None) -> str | None:
    """The date printed alone on a line of the cover pages, as YYYY-MM-DD, or YYYY-MM when no day is printed. The
    cover is the pages before the first numbered page, or the first two pages when no page is numbered; the body
    is never read, so a date heading a chart or balance sheet cannot be taken for the publication date."""
    cover = _cover(pages, body)
    for page in cover:
        for line in page:
            s = line.strip()
            m = re.fullmatch(r"(\d{1,2})\s+(" + _MONTH_WORD + r")\s+(\d{4})", s)
            if m:
                return dt.date(int(m[3]), _MONTH_NUMBER[m[2].lower()], int(m[1])).isoformat()
            m = re.fullmatch(r"(" + _MONTH_WORD + r")\s+(\d{4})", s)
            if m:
                return f"{m[2]}-{_MONTH_NUMBER[m[1].lower()]:02d}"
    # A Budget paper's cover dates the paper after "on the occasion of the Budget", which pypdf may join to one line.
    text = " ".join(line.strip() for page in cover for line in page)
    m = re.search(r"on the occasion of the Budget \S+\s+(\d{1,2})\s+(" + _MONTH_WORD + r")\s+(\d{4})", text)
    if m:
        return dt.date(int(m[3]), _MONTH_NUMBER[m[2].lower()], int(m[1])).isoformat()
    return None


def treasury_forecasts(text: str, document: str | None = None) -> TreasuryForecasts:
    """Forecasts, budget aggregates, table notes and publication date from the text of Budget Paper No. 1 or MYEFO
    as fetch._pdf_text gives it. document ("myefo" or "budget") says which document it is; by default it is read
    from the running headers."""
    pages = _pages(text)
    lines = [line for page in pages for line in page + [PAGE_BREAK]]
    named = _document_kind(lines)
    if document and named and named != document:
        raise ValueError(f"expected the {document} document, but its running headers name the {named}")
    document = document or named

    economic: dict[tuple[str, str], float] = {}
    outcome_years: tuple[str, ...] = ()
    labels: dict[str, str] = {}
    printed: dict[tuple[str, str], str] = {}
    order: list[str] = []
    notes: dict[str, list[str]] = {}
    for table in _tables(lines, re.compile(r"^Table\s+\d+(\.\d+)*:?\s+Major economic parameters", re.I)):
        found: dict[str, str] = {}
        found_printed: dict[tuple[str, str], str] = {}
        found_order: list[str] = []
        values, _ = _economic_table(table.lines, known_only=False, labels=found, printed=found_printed,
                                    order=found_order)
        if all(any(k == item for k, _ in values) for item in _TREASURY_REQUIRED):
            _, years = _economic_table(table.lines, known_only=False, labels={}, printed={}, order=[], outcomes=True)
            economic, labels, printed, order, outcome_years = values, found, found_printed, found_order, years
            notes["economic"] = table.notes
            break
    if not economic:
        raise ValueError("Treasury text has no 'Major economic parameters' table with real GDP, CPI, WPI and "
                         "the unemployment rate")
    # Only the major economic parameters table is read. A detailed domestic economy table's rows have bases its own
    # notes give, and those rows were never read from a live document, so none are added.

    aggregates: dict[tuple[str, str], float] = {}
    for table in _tables(lines, re.compile(r"^Table\s+\d+(\.\d+)*:?\s+Budget aggregates", re.I)):
        found_printed = {}
        aggregates = _aggregates_table(table.lines, labels, document, found_printed)
        if all(any(k == f"{m}_{u}" for k, _ in aggregates) for m in _AGGREGATES_REQUIRED for u in ("bn", "pct_gdp")):
            printed.update(found_printed)
            notes["aggregates"] = table.notes
            break
    else:
        raise ValueError("Treasury text has no 'Budget aggregates' table giving the underlying cash balance and "
                         "net debt in $ billion and per cent of GDP")

    return TreasuryForecasts(economic=economic, aggregates=aggregates, labels=labels,
                             published=_publication_date(pages, _body_start(pages)), outcome_years=outcome_years,
                             notes=notes, as_printed=printed, rows=tuple(order), document=document)


def treasury_release_date(index_html: str) -> str | None:
    """The release date an index page states ("was released on Friday 11 December 2026") as YYYY-MM-DD, or None."""
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", index_html)).replace("\u00a0", " "))
    m = re.search(r"released on (?:\w+day )?(\d{1,2}) (" + _MONTH_WORD + r") (\d{4})", text)
    if not m:
        return None
    return dt.date(int(m[3]), _MONTH_NUMBER[m[2].lower()], int(m[1])).isoformat()


def treasury_document_date(index_html: str, forecasts: TreasuryForecasts) -> str:
    """The day a Treasury document was released, as YYYY-MM-DD: the date its index page states, else the day printed
    on its cover. Raises ValueError when neither gives a day, so an undated document is never ranked or shown."""
    released = treasury_release_date(index_html)
    if released:
        return released
    if forecasts.published and re.fullmatch(r"\d{4}-\d{2}-\d{2}", forecasts.published):
        return forecasts.published
    raise ValueError("Treasury document states no release date: its index page gives none and its cover prints no "
                     "day")


def _is_numeric_token(token: str) -> bool:
    return _fraction_value(token.rstrip("%,;")) is not None or bool(_FISCAL_YEAR.fullmatch(token)) or \
        token in {"$b", "$m", "%", "GDP"}


def _mostly_numeric(line: str) -> bool:
    """At least two numbers, and numbers and marks for values not shown ("na", "*") make up half the tokens
    ("2027-28 (e) 822,867 853,867 -31,000 na na na na na na")."""
    tokens = line.split()
    numeric = sum(_is_numeric_token(t) for t in tokens)
    missing = sum(t.lower() in _MISSING for t in tokens)
    return numeric >= 2 and (numeric + missing) * 2 >= len(tokens)


def _is_table_row(line: str) -> bool:
    """A line of mostly numbers, or a label followed by at least two values ("Current account balance (per cent of
    GDP) -2.5 -1 3/4 -2 3/4 -4"). A prose line that ends in one number is not a row."""
    if _mostly_numeric(line):
        return True
    row = _split_row(line)
    if not row:
        return False
    cells = _parse_cells(row[1])
    return cells is not None and len(cells) >= 2 and any(v is not None for v, _ in cells)


_DASH_BULLET = re.compile(r"^[\u2013\u2014-]\s+(?=\S)")


def _prose_lines(text: str) -> list[str]:
    """Body lines with page furniture, tables, chart labels and table notes removed; "" marks a block break.

    A note line ("a) ...", "iv) ...") directly after a table row is a table note in any mode, never prose. So is
    one anywhere else, unless it opens or continues a list that a line ending in a colon introduces, and so is any
    line that opens with "*", Treasury's footnote mark. A dash that opens a line after a finished sentence or a
    break is a sub-bullet and becomes a bullet mark.
    """
    pages = _pages(text)
    out: list[str] = []
    after_row = False
    list_open = False
    mode = "prose"
    for page in pages[_body_start(pages) or 0:]:
        # Prose before a table or notes that end a page does not run on to the next page
        if mode != "prose" and out and out[-1]:
            out.append("")
        mode = "prose"
        for i, raw in enumerate(page):
            line = raw.replace("\u00a0", " ").strip()
            if not line or _is_furniture(line):
                continue
            if mode == "note":
                if _NOTE_END.search(line):
                    mode = "after_note"
                continue
            if mode == "after_note" and not _NOTE_START.match(line) and _more_notes_follow(page, i) is not None:
                continue
            if _TABLE_CAPTION.match(line):
                out.append("")
                mode = "table"
                after_row = False
                continue
            is_source = line.lower().startswith(("source", "note"))
            lettered = bool(_LETTERED.match(line))
            in_list = lettered and mode == "prose" and bool(out) and (out[-1].endswith(":") or list_open)
            if _NOTE_START.match(line) and (mode in ("table", "after_note") or is_source or after_row
                                            or line.startswith("*") or (lettered and not in_list)):
                mode = "note" if not _NOTE_END.search(line) else "after_note"
                after_row = False
                continue
            row = _is_table_row(line)
            after_row = row
            if mode == "table" and (row or len(line) < 45):
                continue
            if mode != "prose":
                out.append("")
                mode = "prose"
                list_open = False
            if row:
                continue
            if lettered:
                list_open = True
            elif out and out[-1] and _NOTE_END.search(out[-1]):
                list_open = False
            bullet = _DASH_BULLET.match(line)
            if bullet and (not out or not out[-1] or _SENTENCE_END.search(out[-1])):
                line = "\u25aa " + line[bullet.end():]
            out.append(line)
    return out


# Words that open a sentence and are capitalised only there. A proper noun such as "Australia's" is not one: it
# often begins a line in the middle of a sentence.
_SENTENCE_OPENERS = {"The", "This", "These", "In", "Our", "Over", "Since", "While", "From", "Under", "As", "With",
                     "It", "Its"}
_NEIGHBOURS = 3


def _is_heading_end(line: str, nxt: str | None, prev: str | None = None, width: int = 0) -> bool:
    """True when a line without closing punctuation still ends its block, as a heading or label does.

    prev is the line before (None or "" at the start of a block) and width the longest line near this one, the
    width the text is set to. A line that starts a block and is short enough that the next line's first word would
    have fitted on it was ended on purpose, so it is a heading, not a line wrapped in the middle of a sentence."""
    if _SENTENCE_END.search(line):
        return False
    if not nxt:
        return True
    if line.endswith((",", ";", "-", "\u2013")) or line.rsplit(" ", 1)[-1] in {"and", "or"}:
        return False
    starts_block = nxt[:1].isupper() or nxt[:1] in "\u2022\u25aa\u2013" or nxt[:1].isdigit()
    if starts_block and len(line) < 0.8 * len(nxt):
        return True
    if not (line[:1].isupper() and line[-1:].isalpha()):
        return False
    after_block = not prev or bool(_SENTENCE_END.search(prev))
    if after_block and nxt[:1].isupper() and len(line) + 1 + len(nxt.split(" ", 1)[0]) < 0.9 * width:
        return True
    return nxt.split(" ", 1)[0] in _SENTENCE_OPENERS


def _paragraphs(lines: list[str]) -> list[str]:
    paragraphs: list[str] = []
    current = ""
    for i, line in enumerate(lines):
        if not line:
            if current:
                paragraphs.append(current)
            current = ""
            continue
        if line[:1] in "\u2022\u25aa" and current:
            paragraphs.append(current)
            current = ""
        if not current:
            current = line
        elif current.endswith(("-", "\u2013")) and current[-2:-1].isalnum():
            current += line
        else:
            current += " " + line
        nxt = next((n for n in lines[i + 1:i + 2] if n), None)
        prev = lines[i - 1] if i else None
        width = max((len(n) for n in lines[max(0, i - _NEIGHBOURS):i + _NEIGHBOURS + 1]), default=0)
        if _SENTENCE_END.search(line) or _is_heading_end(line, nxt, prev, width):
            paragraphs.append(current)
            current = ""
    if current:
        paragraphs.append(current)
    return paragraphs


_ABBREVIATIONS = {"no", "nos", "e.g", "i.e", "etc", "mr", "mrs", "ms", "dr", "prof", "st", "approx", "vs", "cf",
                  "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "pty",
                  "co", "inc", "ltd", "u.s", "u.k", "fig", "vol", "pp", "p"}


def _split_sentences(paragraph: str) -> list[str]:
    sentences = []
    start = 0
    for m in re.finditer(r"[.!?][\"'\u2019\u201d)]*\s+(?=[\"'\u2018\u201c(]?[A-Z0-9$])", paragraph):
        before = paragraph[start:m.start() + 1]
        word = re.search(r"(\S+)\.$", before)
        if word and (word.group(1).lower().lstrip("(") in _ABBREVIATIONS or re.fullmatch(r"[A-Z]", word.group(1))):
            continue
        sentences.append(paragraph[start:m.end()].strip())
        start = m.end()
    sentences.append(paragraph[start:].strip())
    return [s for s in sentences if s]


def treasury_sentences(text: str) -> list[str]:
    """The document's prose as clean sentences, without page furniture, headings, tables, chart labels or notes.
    A sentence printed more than once is kept once, where it first appears."""
    out: list[str] = []
    for paragraph in _paragraphs(_prose_lines(text)):
        paragraph = re.sub(r"\s+", " ", paragraph).strip()
        if paragraph[:1] in "\u2022\u25aa":
            paragraph = paragraph[1:].strip()
            if not _SENTENCE_END.search(paragraph):
                paragraph = re.sub(r"(?:[,;]\s*(?:and|or)|[,;]|\s+(?:and|or))$", "", paragraph).strip()
            if len(paragraph.split()) >= 4:
                out.append(paragraph)
            continue
        for sentence in _split_sentences(paragraph):
            # A sentence opening in lower case is the second half of one whose first half was cut off, and one
            # opening with a note mark is a table note
            if sentence[:1].islower() or _NOTE_START.match(sentence):
                continue
            if _SENTENCE_END.search(sentence) and len(sentence.split()) >= 3:
                out.append(sentence)
    return list(dict.fromkeys(out))


# Index pages


class _LinkCollector(HTMLParser):
    """Links with the text of the first cell of the table row each sits in."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base: str | None = None
        self.links: list[tuple[str, str, str]] = []
        self._row_label: list[str] | None = None
        self._cell: list[str] | None = None
        self._cells = 0
        self._anchor: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "base" and a.get("href"):
            self.base = a["href"]
        elif tag == "tr":
            self._row_label, self._cells = None, 0
        elif tag in ("td", "th"):
            self._cells += 1
            self._cell = [] if self._cells == 1 else None
        elif tag == "a" and a.get("href"):
            self._anchor = (a["href"], [])

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            self._row_label = self._cell
            self._cell = None
        elif tag == "a" and self._anchor:
            href, text = self._anchor
            label = " ".join(self._row_label or []) if self._row_label is not None else ""
            self.links.append((href, " ".join(text), label))
            self._anchor = None
        elif tag == "tr":
            self._row_label = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)
        if self._anchor:
            self._anchor[1].append(data)


def _pdf_key(label: str, filename: str) -> str:
    text = re.sub(r"\s+", " ", label.replace("\u00a0", " ")).strip()
    m = re.search(r"Budget Paper No\.?\s*(\d+)", text, re.I)
    if m:
        return f"bp{m.group(1)}"
    m = re.match(r"(Part|Statement|Appendix|Attachment|Chapter)\s+([A-Z0-9]+)\b", text, re.I)
    if m:
        return f"{m.group(1).lower()}_{m.group(2).lower()}"
    m = re.match(r"bp(\d+)[_.\-]", filename, re.I)
    if m:
        return f"bp{m.group(1)}"
    if _FISCAL_YEAR.search(filename) and not re.search(r"\b(part|app|statement)", filename, re.I):
        return "full"
    return _slug(text) or _slug(re.sub(r"\.pdf$", "", filename, flags=re.I))


class NotPublished(ValueError):
    """The publisher's site says it has no page at the address, though it answers as if it did (HTTP 200)."""


_NOT_FOUND = re.compile(r"<h1\b[^>]*>\s*Page not found\s*</h1>", re.I)


def treasury_pdf_links(index_html: str, base_url: str) -> dict[str, str]:
    """Absolute PDF URLs on a Treasury index page keyed by short name ("full", "part_1", "bp1", "appendix_a")."""
    parser = _LinkCollector()
    parser.feed(index_html)
    base = urljoin(base_url, parser.base) if parser.base else base_url
    out: dict[str, str] = {}
    for href, text, label in parser.links:
        url = urljoin(base, html.unescape(href.strip()))
        path = urlsplit(url).path
        if not path.lower().endswith(".pdf") or url in out.values():
            continue
        filename = path.rsplit("/", 1)[-1]
        key = _pdf_key(label or text, filename)
        if key in out:
            key = _slug(filename[:-4])
        out[key] = url
    if not out and _NOT_FOUND.search(index_html):
        raise NotPublished(f"the site says there is no page at {base_url}")
    if not out:
        raise ValueError(f"no PDF links on the Treasury index page {base_url}")
    return out


# RBA Statement on Monetary Policy


class _TableCollector(HTMLParser):
    """Tables as caption text, subtitle (a caption's div.sub), rows of (tag, text, class) cells and footnotes (each
    <p> or <li> of the table's tfoot, else each tfoot cell), plus the page title. Footnote markers in <sup> are left
    out of cells and subtitles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[dict] = []
        self.title = ""
        self._in_title = False
        self._depth = 0
        self._caption: list[str] | None = None
        self._sub: list[str] | None = None
        self._sub_depth = 0
        self._row: list[tuple[str, str, str]] | None = None
        self._cell: tuple[str, list[str], str] | None = None
        self._sup = 0
        self._tfoot = False
        self._note: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "table":
            self._depth += 1
            if self._depth == 1:
                self.tables.append({"caption": "", "subtitle": "", "rows": [], "notes": [], "foot_cells": [],
                                    "id": a.get("id") or "", "class": a.get("class") or ""})
        elif self._depth != 1:
            return
        elif tag == "caption":
            self._caption = []
        elif tag == "div" and self._caption is not None:
            if self._sub is not None:
                self._sub_depth += 1
            elif "sub" in (a.get("class") or "").split():
                self._sub, self._sub_depth = [], 1
        elif tag == "tfoot":
            self._tfoot = True
        elif tag in ("p", "li") and self._tfoot:
            self._note = []
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = (tag, [], a.get("class") or "")
        elif tag == "sup":
            self._sup += 1
        elif tag == "br" and self._note is not None:
            self._note.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "table":
            self._depth -= 1
        elif self._depth != 1:
            return
        elif tag == "div" and self._sub is not None:
            self._sub_depth -= 1
            if self._sub_depth == 0:
                self.tables[-1]["subtitle"] = _clean_text("".join(self._sub))
                self._sub = None
        elif tag == "caption" and self._caption is not None:
            self.tables[-1]["caption"] = " ".join(self._caption)
            self._caption = None
        elif tag == "tfoot":
            self._tfoot = False
        elif tag in ("p", "li") and self._note is not None:
            for note in _split_notes("".join(self._note)):
                self.tables[-1]["notes"].append(note)
            self._note = None
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            kind, text, cls = self._cell
            self._row.append((kind, _clean_text("".join(text)), cls))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._tfoot:
                self.tables[-1]["foot_cells"].extend(text for _, text, _ in self._row if text)
            else:
                self.tables[-1]["rows"].append(self._row)
            self._row = None
        elif tag == "sup":
            self._sup = max(0, self._sup - 1)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._caption is not None:
            self._caption.append(data)
        if self._sub is not None and not self._sup:
            self._sub.append(data)
        if self._note is not None:
            self._note.append(re.sub(r"\s+", " ", data))  # only a <br> starts a new line, not the page's source
        if self._cell is not None and not self._sup:
            self._cell[1].append(data)


def _split_notes(text: str) -> list[str]:
    """A footnote block as its notes: split at line breaks and where a marker such as "(b) " follows the end of a
    sentence ("... 28 October.(b) Forecasts ...")."""
    parts = re.split(r"\n|(?<=[.!?])\s*(?=\([a-z]\)\s)", text.replace("\u00a0", " "))
    return [c for c in (_clean_text(p) for p in parts) if c]


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def _quarter(label: str) -> str | None:
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", label.strip())
    if not m:
        return None
    month = _MONTH_NUMBER.get(m[1].lower())
    quarter = _QUARTER_OF_MONTH.get(month or 0)
    return f"{m[2]}-Q{quarter}" if quarter else None


def _smp_issue(parser: _TableCollector, page: str) -> str:
    texts = [parser.title, html.unescape(re.sub(r"<[^>]+>", " ", page))]
    for text in texts:
        m = re.search(r"Statement on Monetary Policy\s*[\u2013\u2014\-|:]*\s*(" + _MONTH_WORD + r")\s+(\d{4})",
                      re.sub(r"\s+", " ", text))
        if m:
            return f"{m[2]}-{_MONTH_NUMBER[m[1].lower()]:02d}"
    raise ValueError("SMP page does not name its issue month and year")


def smp_forecasts(html: str) -> SmpForecasts:
    """The RBA forecast table as {(item, "2026-Q4"): value}, with the issue month taken from the page, the rows in
    the order and sections the table prints them, each value's printed text, and the table's subtitle and notes.
    A row label printed twice raises, rather than one row silently replacing the other."""
    parser = _TableCollector()
    parser.feed(html)
    table = next((t for t in parser.tables if re.search(r"forecast table", t["caption"], re.I)), None) or \
        next((t for t in parser.tables if "forecast" in t["class"] or "forecast" in t["caption"].lower()), None)
    if table is None:
        raise ValueError("SMP page has no forecast table")

    periods: list[str | None] = []
    values: dict[tuple[str, str], float] = {}
    printed: dict[tuple[str, str], str] = {}
    shaded: list[tuple[str, str]] = []
    labels: dict[str, str] = {}
    order: list[str] = []
    sections: dict[str, str] = {}
    section = ""
    for row in table["rows"]:
        if not periods:
            found = [_quarter(text) for _, text, _ in row[1:]]
            if any(found):
                periods = found
            continue
        if len(row) == 1 and row[0][0] == "th":
            section = row[0][1]
            continue
        if len(row) < 2 or row[0][0] != "th":
            continue
        label = row[0][1]
        key = _SMP_ITEMS.get(_label_key(label)) or _slug(label)
        if key in labels:
            raise ValueError(f"SMP forecast table prints the row '{row_label(label)}' twice")
        labels[key] = row_label(label)
        order.append(key)
        if section:
            sections[key] = section
        for (_, text, cls), period in zip(row[1:], periods):
            if period is None:
                continue
            value = _fraction_value(text.replace(" ", ""))
            if value is None:
                continue
            values[(key, period)] = float(value)
            printed[(key, period)] = text
            if "highlight" in cls.split():
                shaded.append((key, period))
    if not periods:
        raise ValueError("SMP forecast table has no quarter column headings")
    missing = [item for item in _SMP_REQUIRED if not any(k == item for k, _ in values)]
    if missing:
        raise ValueError(f"SMP forecast table is missing rows: {', '.join(missing)}")
    subtitle = table["subtitle"]
    footnotes = table["notes"] or table["foot_cells"]
    columns = list(dict.fromkeys(p for p in periods if p is not None))
    actual_periods = tuple(p for p in columns
                           if any(q == p for _, q in shaded) and all(c in shaded for c in values if c[1] == p))
    return SmpForecasts(values=values, issue=_smp_issue(parser, html), labels=labels,
                        actual_periods=actual_periods, subtitle=subtitle,
                        notes=([subtitle] if subtitle else []) + footnotes, rows=tuple(order), sections=sections,
                        as_printed=printed, actual_cells=tuple(shaded))


def latest_smp_url(rss_xml: str) -> str:
    """The link of the newest item in the RBA Statement on Monetary Policy RSS feed."""
    try:
        root = ET.fromstring(rss_xml.encode() if isinstance(rss_xml, str) else rss_xml)
    except ET.ParseError as exc:
        raise ValueError(f"SMP RSS feed is not valid XML: {exc}") from exc
    items = []
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] != "item":
            continue
        link = date = ""
        for child in item:
            name = child.tag.rsplit("}", 1)[-1]
            if name == "link" and not link:
                link = (child.text or "").strip()
            elif name in ("date", "pubDate") and not date:
                date = (child.text or "").strip()
        if link:
            items.append((date, link))
    if not items:
        raise ValueError("SMP RSS feed has no item with a link")
    if all(d for d, _ in items) and all(re.match(r"\d{4}-\d{2}-\d{2}", d) for d, _ in items):
        return max(items)[1]
    return items[0][1]
