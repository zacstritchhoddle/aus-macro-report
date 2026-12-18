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
_MISSING = {"-", "\u2013", "\u2014", "na", "n.a.", "..", "nfp", "\u2026"}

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


@dataclass(frozen=True)
class SmpForecasts:
    """values {(item, "2026-Q4"): float}, issue "YYYY-MM", and the periods the table shades as historical data."""

    values: dict[tuple[str, str], float]
    issue: str
    actual_periods: tuple[str, ...] = field(default=())
    labels: dict[str, str] = field(default_factory=dict)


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


def _parse_values(text: str, expected: int | None = None) -> list[float | None] | None:
    """Numbers in a table row, joining a whole number with the fraction after it ("1 3/4") when that fits.

    With expected set, the row must hold exactly that many values. Missing cells printed as a dash or "na"
    count as None. Returns None when the text is not a row of numbers.
    """
    tokens = text.split()
    if not tokens:
        return None
    parsed: list[tuple[str, Fraction | None]] = []
    for tok in tokens:
        if tok.lower() in _MISSING:
            parsed.append(("missing", None))
            continue
        value = _fraction_value(tok)
        if value is None:
            return None
        bare = tok.lstrip(_DASHES)
        kind = "frac" if re.fullmatch(r"\d+/\d+|[\u00bc\u00bd\u00be]", bare) else (
            "whole" if bare.isdigit() else "number")
        parsed.append((kind, value))

    def walk(i: int) -> list[list[Fraction | None]]:
        if i == len(parsed):
            return [[]]
        kind, value = parsed[i]
        options = []
        if kind == "whole" and i + 1 < len(parsed) and parsed[i + 1][0] == "frac":
            frac = parsed[i + 1][1]
            sign = -1 if value < 0 or tokens[i][:1] in _DASHES else 1
            options.extend([sign * (abs(value) + abs(frac))] + rest for rest in walk(i + 2))
        options.extend([value] + rest for rest in walk(i + 1))
        return options

    for option in walk(0):
        if expected is None or len(option) == expected:
            return [None if v is None else float(v) for v in option]
    return None


_ROW = re.compile(r"^(?P<label>[A-Za-z][^\n]*?)\s+(?P<rest>[" + _DASHES + r"]?[\d\u00bc\u00bd\u00be].*?|na\b.*?)\s*$")


def _split_row(line: str) -> tuple[str, str] | None:
    """A table row split into its label and the text holding its numbers, or None."""
    m = _ROW.match(line.strip())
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
_NOTE_START = re.compile(r"^(\(?[a-z]\)\s|\*\s|(Sources?|Notes?)\s*:)", re.I)
_SENTENCE_END = re.compile(r"[.!?:][\"'\u2019\u201d)]*$")


def _pages(text: str) -> list[list[str]]:
    return [page.splitlines() for page in text.split(PAGE_BREAK)]


def _is_furniture(line: str) -> bool:
    s = line.strip()
    return any(p.search(s) for p in _FURNITURE)


def _body_start(pages: list[list[str]]) -> int:
    """Index of the first page carrying an Arabic page number, which ends the cover and contents."""
    for i, page in enumerate(pages):
        if _BODY_PAGE.search("\n".join(line.strip() for line in page)):
            return i
    return 0


def _table_lines(lines: list[str], caption: re.Pattern[str]) -> list[list[str]]:
    """For each caption match, the lines after it up to its notes, with page furniture removed."""
    blocks = []
    for i, line in enumerate(lines):
        if caption.search(line.strip()):
            block = []
            for nxt in lines[i + 1:i + 60]:
                s = nxt.strip()
                if s == PAGE_BREAK or _is_furniture(s):
                    continue
                if _NOTE_START.match(s) or _TABLE_CAPTION.match(s):
                    break
                block.append(nxt)
            blocks.append(block)
    return blocks


def row_label(label: str) -> str:
    """A row label as the publisher prints it, without footnote markers such as "(c)"."""
    text = html.unescape(label).replace("\u00a0", " ")
    text = re.sub(r"\(\s*[a-z]\s*\)", " ", text)
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip()


def _economic_table(block: list[str], known_only: bool, labels: dict[str, str]) -> tuple[dict[tuple[str, str], float], tuple[str, ...]]:
    years: list[str] = []
    outcome = False
    values: dict[tuple[str, str], float] = {}
    for line in block:
        if not years:
            if re.search(r"\boutcomes?\b", line, re.I):
                outcome = True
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
        numbers = _parse_values(rest, len(years))
        if numbers is None or not key:
            continue
        labels.setdefault(key, row_label(label))
        for year, number in zip(years, numbers):
            if number is not None:
                values.setdefault((key, year), number)
    return values, tuple(years[:1]) if outcome and years else ()


def _aggregates_table(block: list[str], labels: dict[str, str]) -> dict[tuple[str, str], float]:
    """Budget aggregates in either layout: $b and % GDP side by side, or a "Per cent of GDP" row under each $b row."""
    years: list[str] = []
    paired = False
    section: str | None = None
    taken: set[str] = set()
    out: dict[tuple[str, str], float] = {}

    def store(measure: str, numbers: list[float | None], unit: str) -> None:
        for year, number in zip(years, numbers):
            if number is not None:
                out[(f"{measure}_{unit}", year)] = number

    for line in block:
        s = line.strip()
        if not s:
            continue
        if not years:
            tokens = s.split()
            run = []
            for tok in tokens:
                fy = _fiscal_years(tok)
                if not fy:
                    if run:
                        break
                    continue
                run.append(fy[0])
            if len(run) >= 2:
                years = run
            continue
        if "%" in s and "GDP" in s and not re.search(r"\d", s.replace("%", "")):
            paired = True
            continue
        row = _split_row(s)
        label, rest = row if row else (s, "")
        key = _label_key(label)
        measure = next((m for name, m in _AGGREGATES.items() if key == name), None)
        if measure is not None:
            section = measure
            labels.setdefault(measure, row_label(label))
            if not rest:
                continue
        elif section is None or section in taken:
            continue
        if not rest:
            continue
        if paired:
            numbers = _parse_values(rest)
            if numbers is None or len(numbers) < 2 * len(years):
                continue
            store(section, numbers[0:2 * len(years):2], "bn")
            store(section, numbers[1:2 * len(years):2], "pct_gdp")
            taken.add(section)
        else:
            numbers = _parse_values(rest)
            if numbers is None or len(numbers) < len(years):
                continue
            if measure is not None:
                store(section, numbers[:len(years)], "bn")
            elif key.startswith("per cent of gdp"):
                store(section, numbers[:len(years)], "pct_gdp")
                taken.add(section)
    return out


def _publication_date(pages: list[list[str]], body: int) -> str | None:
    """The date printed alone on a line of the cover pages, as YYYY-MM-DD, or YYYY-MM when no day is printed. When
    no page carries a page number, the first two pages are read as the cover."""
    for page in pages[:body or 2]:
        for line in page:
            s = line.strip()
            m = re.fullmatch(r"(\d{1,2})\s+(" + _MONTH_WORD + r")\s+(\d{4})", s)
            if m:
                return dt.date(int(m[3]), _MONTH_NUMBER[m[2].lower()], int(m[1])).isoformat()
            m = re.fullmatch(r"(" + _MONTH_WORD + r")\s+(\d{4})", s)
            if m:
                return f"{m[2]}-{_MONTH_NUMBER[m[1].lower()]:02d}"
    # A Budget paper's cover dates the paper after "on the occasion of the Budget", which pypdf may join to one line.
    cover = " ".join(line.strip() for page in pages[:4] for line in page)
    m = re.search(r"on the occasion of the Budget \S+\s+(\d{1,2})\s+(" + _MONTH_WORD + r")\s+(\d{4})", cover)
    if m:
        return dt.date(int(m[3]), _MONTH_NUMBER[m[2].lower()], int(m[1])).isoformat()
    return None


def treasury_forecasts(text: str) -> TreasuryForecasts:
    """Forecasts, budget aggregates and publication date from the pypdf text of Budget Paper No. 1 or MYEFO."""
    pages = _pages(text)
    lines = [line for page in pages for line in page + [PAGE_BREAK]]

    economic: dict[tuple[str, str], float] = {}
    outcome_years: tuple[str, ...] = ()
    labels: dict[str, str] = {}
    for block in _table_lines(lines, re.compile(r"^Table\s+\d+(\.\d+)*:?\s+Major economic parameters", re.I)):
        found: dict[str, str] = {}
        values, outcome_years = _economic_table(block, known_only=False, labels=found)
        if all(any(k == item for k, _ in values) for item in _TREASURY_REQUIRED):
            economic, labels = values, found
            break
    if not economic:
        raise ValueError("Treasury text has no 'Major economic parameters' table with real GDP, CPI, WPI and "
                         "the unemployment rate")
    for block in _table_lines(lines, re.compile(r"^Table\s+\d+(\.\d+)*:?\s+Domestic economy forecasts", re.I)):
        extra, _ = _economic_table(block, known_only=True, labels=labels)
        for key, value in extra.items():
            economic.setdefault(key, value)

    aggregates: dict[tuple[str, str], float] = {}
    for block in _table_lines(lines, re.compile(r"^Table\s+\d+(\.\d+)*:?\s+Budget aggregates", re.I)):
        aggregates = _aggregates_table(block, labels)
        if all(any(k == f"{m}_{u}" for k, _ in aggregates) for m in _AGGREGATES_REQUIRED for u in ("bn", "pct_gdp")):
            break
    else:
        raise ValueError("Treasury text has no 'Budget aggregates' table giving the underlying cash balance and "
                         "net debt in $ billion and per cent of GDP")

    return TreasuryForecasts(economic=economic, aggregates=aggregates, labels=labels,
                             published=_publication_date(pages, _body_start(pages)), outcome_years=outcome_years)


def treasury_release_date(index_html: str) -> str | None:
    """The release date an index page states ("was released on Friday 11 December 2026") as YYYY-MM-DD, or None."""
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", index_html)).replace("\u00a0", " "))
    m = re.search(r"released on (?:\w+day )?(\d{1,2}) (" + _MONTH_WORD + r") (\d{4})", text)
    if not m:
        return None
    return dt.date(int(m[3]), _MONTH_NUMBER[m[2].lower()], int(m[1])).isoformat()


def _is_numeric_token(token: str) -> bool:
    return _fraction_value(token.rstrip("%,;")) is not None or bool(_FISCAL_YEAR.fullmatch(token)) or \
        token in {"$b", "$m", "%", "GDP"}


def _mostly_numeric(line: str) -> bool:
    tokens = line.split()
    numeric = sum(_is_numeric_token(t) for t in tokens)
    return numeric >= 2 and numeric * 2 >= len(tokens)


def _looks_like_table_row(line: str) -> bool:
    return _mostly_numeric(line) or len(line) < 45


def _prose_lines(text: str) -> list[str]:
    """Body lines with page furniture, tables, chart labels and table notes removed; "" marks a block break."""
    pages = _pages(text)
    out: list[str] = []
    for page in pages[_body_start(pages):]:
        mode = "prose"
        for raw in page:
            line = raw.replace("\u00a0", " ").strip()
            if not line or _is_furniture(line):
                continue
            if mode == "note":
                if _SENTENCE_END.search(line):
                    mode = "after_note"
                continue
            if _TABLE_CAPTION.match(line):
                out.append("")
                mode = "table"
                continue
            is_source = line.lower().startswith(("source", "note"))
            if _NOTE_START.match(line) and (mode in ("table", "after_note") or is_source):
                mode = "note" if not _SENTENCE_END.search(line) else "after_note"
                continue
            if mode == "table" and _looks_like_table_row(line):
                continue
            if mode != "prose":
                out.append("")
                mode = "prose"
            if _mostly_numeric(line):
                continue
            out.append(line)
    return out


_SENTENCE_OPENERS = {"The", "This", "These", "In", "Our", "Over", "Since", "While", "From", "Under", "As", "With",
                     "It", "Its", "Australia\u2019s", "Australia's"}


def _is_heading_end(line: str, nxt: str | None) -> bool:
    """True when a line without closing punctuation still ends its block, as a heading or label does."""
    if _SENTENCE_END.search(line):
        return False
    if not nxt:
        return True
    if line.endswith((",", ";", "-", "\u2013")) or line.rsplit(" ", 1)[-1] in {"and", "or"}:
        return False
    starts_block = nxt[:1].isupper() or nxt[:1] in "\u2022\u25aa\u2013" or nxt[:1].isdigit()
    if starts_block and len(line) < 0.8 * len(nxt):
        return True
    return line[:1].isupper() and line[-1:].isalpha() and nxt.split(" ", 1)[0] in _SENTENCE_OPENERS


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
        if _SENTENCE_END.search(line) or _is_heading_end(line, nxt):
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
    """The document's prose as clean sentences, without page furniture, headings, tables, chart labels or notes."""
    out = []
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
            if _SENTENCE_END.search(sentence) and len(sentence.split()) >= 3:
                out.append(sentence)
    return out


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
    if not out:
        raise ValueError(f"no PDF links on the Treasury index page {base_url}")
    return out


# RBA Statement on Monetary Policy


class _TableCollector(HTMLParser):
    """Tables as caption text and rows of (tag, text, class) cells, plus the page title."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[dict] = []
        self.title = ""
        self._in_title = False
        self._depth = 0
        self._caption: list[str] | None = None
        self._row: list[tuple[str, str, str]] | None = None
        self._cell: tuple[str, list[str], str] | None = None
        self._sup = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "table":
            self._depth += 1
            if self._depth == 1:
                self.tables.append({"caption": "", "rows": [], "id": a.get("id") or "", "class": a.get("class") or ""})
        elif self._depth != 1:
            return
        elif tag == "caption":
            self._caption = []
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = (tag, [], a.get("class") or "")
        elif tag == "sup":
            self._sup += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "table":
            self._depth -= 1
        elif self._depth != 1:
            return
        elif tag == "caption" and self._caption is not None:
            self.tables[-1]["caption"] = " ".join(self._caption)
            self._caption = None
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            kind, text, cls = self._cell
            self._row.append((kind, re.sub(r"\s+", " ", "".join(text).replace("\u00a0", " ")).strip(), cls))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.tables[-1]["rows"].append(self._row)
            self._row = None
        elif tag == "sup":
            self._sup = max(0, self._sup - 1)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._caption is not None:
            self._caption.append(data)
        if self._cell is not None and not self._sup:
            self._cell[1].append(data)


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
    """The RBA forecast table as {(item, "2026-Q4"): value}, with the issue month taken from the page."""
    parser = _TableCollector()
    parser.feed(html)
    table = next((t for t in parser.tables if re.search(r"forecast table", t["caption"], re.I)), None) or \
        next((t for t in parser.tables if "forecast" in t["class"] or "forecast" in t["caption"].lower()), None)
    if table is None:
        raise ValueError("SMP page has no forecast table")

    periods: list[str | None] = []
    values: dict[tuple[str, str], float] = {}
    actual: set[str] = set()
    labels: dict[str, str] = {}
    for row in table["rows"]:
        if not periods:
            found = [_quarter(text) for _, text, _ in row[1:]]
            if any(found):
                periods = found
            continue
        if len(row) < 2 or row[0][0] != "th":
            continue
        label = row[0][1]
        key = _SMP_ITEMS.get(_label_key(label)) or _slug(label)
        labels.setdefault(key, row_label(label))
        for (_, text, cls), period in zip(row[1:], periods):
            if period is None:
                continue
            value = _fraction_value(text.replace(" ", ""))
            if value is None:
                continue
            values[(key, period)] = float(value)
            if "highlight" in cls.split():
                actual.add(period)
    if not periods:
        raise ValueError("SMP forecast table has no quarter column headings")
    missing = [item for item in _SMP_REQUIRED if not any(k == item for k, _ in values)]
    if missing:
        raise ValueError(f"SMP forecast table is missing rows: {', '.join(missing)}")
    return SmpForecasts(values=values, issue=_smp_issue(parser, html), labels=labels,
                        actual_periods=tuple(p for p in periods if p in actual))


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
