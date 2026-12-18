"""Parsers for official web pages: the RBA cash rate table, Monetary Policy Board statements, Board meeting
schedules and release schedules, and the ABS release calendar, latest release pages and Labour Force methodology.

Every function is pure: it takes the page text and returns plain values. When something a function needs is not
on the page, it raises ValueError naming what is missing rather than returning partial data."""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Iterator
from html.parser import HTMLParser
from urllib.parse import urljoin

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track",
         "wbr"}
_HIDDEN = {"script", "style", "template", "noscript"}
_BLOCK = {"address", "article", "aside", "blockquote", "br", "caption", "dd", "div", "dl", "dt", "footer",
          "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "section", "table",
          "tbody", "td", "tfoot", "th", "thead", "tr", "ul"}
_IMPLIED_END = {"li": {"li"}, "p": {"p"}, "tr": {"tr", "td", "th"}, "td": {"td", "th"}, "th": {"td", "th"}}
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December")
_DASHES = "\\-\u2010\u2011\u2012\u2013\u2014\u2212"


class _Node:
    """An element in a parsed page, holding child elements and text strings in document order."""

    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs: list[tuple[str, str | None]], parent: _Node | None):
        self.tag = tag
        self.attrs = {k: v or "" for k, v in attrs}
        self.children: list[_Node | str] = []
        self.parent = parent

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def iter(self) -> Iterator[_Node]:
        """Yields this element and every element below it, in document order."""
        stack: list[_Node] = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(c for c in reversed(node.children) if isinstance(c, _Node))

    def find_all(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> list[_Node]:
        """Elements below this one with the given tag, class and attribute values."""
        return [n for n in self.iter() if n is not self and (tag is None or n.tag == tag)
                and (cls is None or cls in n.classes) and all(n.attrs.get(k) == v for k, v in attrs.items())]

    def find(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> _Node | None:
        found = self.find_all(tag, cls, **attrs)
        return found[0] if found else None

    def elements(self, *tags: str) -> list[_Node]:
        """Direct child elements, optionally limited to the given tags."""
        return [c for c in self.children if isinstance(c, _Node) and (not tags or c.tag in tags)]

    def ancestors(self) -> Iterator[_Node]:
        node = self.parent
        while node is not None:
            yield node
            node = node.parent


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#document", [], None)
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        closes = _IMPLIED_END.get(tag, set())
        while len(self._stack) > 1 and self._stack[-1].tag in closes:
            self._stack.pop()
        node = _Node(tag, attrs, self._stack[-1])
        self._stack[-1].children.append(node)
        if tag not in _VOID:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._stack) - 1, 0, -1):
            if self._stack[i].tag == tag:
                del self._stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


def _parse(html: str) -> _Node:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


def _text(node: _Node, skip: Callable[[_Node], bool] | None = None) -> str:
    """The visible text of an element with whitespace collapsed. Elements for which skip is true are left out."""
    parts: list[str] = []

    def walk(n: _Node) -> None:
        if n.tag in _HIDDEN or (skip is not None and n is not node and skip(n)):
            return
        if n.tag in _BLOCK:
            parts.append(" ")
        for child in n.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                walk(child)
        if n.tag in _BLOCK:
            parts.append(" ")

    walk(node)
    return " ".join("".join(parts).split())


def _is_sup(node: _Node) -> bool:
    return node.tag == "sup"


def _is_note_marker(node: _Node) -> bool:
    """True for a footnote reference: a sup holding a link within the page, or an element marked as a footnote."""
    if any("footnote" in c or c in {"fn", "fn-ref"} for c in node.classes):
        return True
    return node.tag == "sup" and any(a.attrs.get("href", "").startswith("#") for a in node.find_all("a"))


def _ancestors_within(node: _Node, top: _Node) -> list[_Node]:
    """Ancestors of node below top, nearest first."""
    out = []
    for a in node.ancestors():
        if a is top:
            break
        out.append(a)
    return out


def _month(name: str) -> int:
    key = name.strip()[:3].lower()
    if key not in _MONTHS:
        raise ValueError(f"unrecognised month name {name!r}")
    return _MONTHS.index(key) + 1


def _iso(year: int | str, month: int | str, day: int | str) -> str:
    m = month if isinstance(month, int) else _month(month)
    return dt.date(int(year), m, int(day)).isoformat()


def _date_words(text: str) -> str:
    """ISO date from text such as '9 Dec 2026' or 'Wednesday 23 December 2026'."""
    m = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b", text)
    if not m:
        raise ValueError(f"no date found in {text!r}")
    return _iso(m.group(3), m.group(2), m.group(1))


def _date_numeric(text: str) -> str:
    """ISO date from an ABS style d/mm/yyyy date."""
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
    if not m:
        raise ValueError(f"no d/mm/yyyy date found in {text!r}")
    return _iso(m.group(3), int(m.group(2)), m.group(1))


def _number(text: str) -> float:
    """A float from a figure such as '+0.25', '-43,500', '\u22120.1 pts' or '4.9%'."""
    m = re.fullmatch(rf"\s*([+{_DASHES}]?)\s*(\d[\d,]*(?:\.\d+)?)\s*(?:%|pts?\.?|per cent|percentage points)?\s*",
                     text)
    if not m:
        raise ValueError(f"not a single figure: {text!r}")
    value = float(m.group(2).replace(",", ""))
    return -value if m.group(1) and m.group(1) != "+" else value


def _canonical(root: _Node) -> str | None:
    for link in root.find_all("link"):
        if "canonical" in link.attrs.get("rel", "").split() and link.attrs.get("href"):
            return link.attrs["href"]
    return None


def _header_cells(table: _Node) -> list[str]:
    """Lower-case text of the cells in a table's header row."""
    head = table.find("thead")
    row = (head or table).find("tr")
    if row is None:
        return []
    return [_text(c, _is_sup).lower() for c in row.elements("th", "td")]


def _body_rows(table: _Node) -> list[_Node]:
    """Rows of a table outside its thead and tfoot."""
    return [tr for tr in table.find_all("tr")
            if not any(a.tag in {"thead", "tfoot"} for a in tr.ancestors() if a is not table)
            and next((a for a in tr.ancestors() if a.tag == "table"), None) is table]


def _column(headers: list[str], *words: str, required: str) -> int:
    for i, h in enumerate(headers):
        if all(w in h for w in words):
            return i
    raise ValueError(f"table has no {required} column (headers: {headers})")


# RBA cash rate target

def _cash_rate_table(html: str) -> list[dict]:
    root = _parse(html)
    for table in root.find_all("table"):
        headers = _header_cells(table)
        if any("effective date" in h for h in headers) and any("cash rate target" in h for h in headers):
            break
    else:
        raise ValueError("cash rate page has no table headed 'Effective Date' and 'Cash rate target'")
    i_date = _column(headers, "effective date", required="Effective Date")
    i_change = _column(headers, "change", required="Change")
    i_target = _column(headers, "cash rate target", required="Cash rate target")
    rows = []
    for tr in _body_rows(table):
        cells = tr.elements("th", "td")
        if len(cells) <= max(i_date, i_change, i_target):
            continue
        change, target = _text(cells[i_change], _is_sup), _text(cells[i_target], _is_sup)
        try:
            date = _date_words(_text(cells[i_date], _is_sup))
        except ValueError as exc:
            raise ValueError(f"cash rate row has no readable effective date: {_text(tr)!r}") from exc
        links = [a for c in cells for a in c.find_all("a") if a.attrs.get("href")]
        rows.append({"date": date, "change": change, "target": target, "links": links})
    if not rows:
        raise ValueError("cash rate table has no rows")
    return rows


def _is_range(value: str) -> bool:
    return bool(re.search(r"\bto\b", value))


def cash_rate_changes(cash_rate_html: str) -> list[tuple[str, float, float]]:
    """Every decision in the cash rate target table as (effective date ISO, change in percentage points, new target
    per cent), oldest first, including decisions that left the target unchanged. Rows where the page gives a range
    rather than a single figure (early 1990) are left out, as a range has no single value."""
    rows = [(r["date"], _number(r["change"]), _number(r["target"])) for r in _cash_rate_table(cash_rate_html)
            if not _is_range(r["change"]) and not _is_range(r["target"])]
    return sorted(rows)


def latest_policy_decision(cash_rate_html: str, base_url: str) -> dict:
    """The most recent decision in the cash rate target table: effective_date (ISO), change and cash_rate_target
    (per cent), media_release_url and minutes_url (absolute, minutes_url None until the page links the minutes) and
    media_release_number (such as '2026-33', None if the link does not name it)."""
    rows = [r for r in _cash_rate_table(cash_rate_html) if not _is_range(r["change"]) and not _is_range(r["target"])]
    if not rows:
        raise ValueError("cash rate table has no decision with a single target figure")
    latest = max(rows, key=lambda r: r["date"])
    statement = next((a for a in latest["links"] if "statement" in _text(a).lower()
                      or "media release" in a.attrs.get("aria-label", "").lower()), None)
    if statement is None:
        raise ValueError(f"cash rate decision effective {latest['date']} has no media release link")
    minutes = next((a for a in latest["links"] if "minutes" in _text(a).lower()), None)
    number = re.search(r"Media Release\W+(\d{4}-\d+)", statement.attrs.get("aria-label", ""))
    return {
        "effective_date": latest["date"],
        "change": _number(latest["change"]),
        "cash_rate_target": _number(latest["target"]),
        "media_release_url": urljoin(base_url, statement.attrs["href"]),
        "media_release_number": number.group(1) if number else None,
        "minutes_url": urljoin(base_url, minutes.attrs["href"]) if minutes is not None else None,
    }


# Statement by the Monetary Policy Board

def _key_value(root: _Node, key: str) -> _Node | None:
    """The value element beside a 'key' label in an RBA article information box."""
    for k in root.find_all(cls="key"):
        if _text(k).lower() == key.lower():
            return next((v for v in k.parent.elements() if "value" in v.classes), None)
    return None


def policy_statement(html: str) -> dict:
    """A media release page as title, date (ISO decision date), number (such as '2026-33'), url (canonical, or None),
    paragraphs (clean strings in order) and sections (each a heading, None for the opening, and its paragraphs).
    Navigation, related links, footnotes and contact details are left out."""
    root = _parse(html)
    heading = root.find(cls="rss-mr-title") or root.find(itemprop="headline")
    if heading is not None:
        title = _text(heading)
    else:
        h1 = root.find("h1")
        title = _text(h1, lambda n: "page-title-prefix" in n.classes) if h1 is not None else ""
    if not title:
        raise ValueError("statement page has no title")

    number_node = root.find(cls="rss-mr-number") or root.find(itemprop="issueNumber") or _key_value(root, "Number")
    number = re.search(r"\d{4}-\d+", _text(number_node)) if number_node is not None else None
    if number is None:
        raise ValueError("statement page has no media release number")

    time = root.find("time", cls="rss-mr-date") or root.find("time", itemprop="datePublished")
    if time is not None and re.match(r"\d{4}-\d{2}-\d{2}", time.attrs.get("datetime", "")):
        date = dt.date.fromisoformat(time.attrs["datetime"][:10]).isoformat()
    else:
        date_node = time or _key_value(root, "Date")
        if date_node is None:
            raise ValueError("statement page has no date")
        date = _date_words(_text(date_node))

    body = root.find(cls="rss-mr-content") or root.find(itemprop="text")
    if body is None:
        raise ValueError("statement page has no statement body")
    sections: list[dict] = [{"heading": None, "paragraphs": []}]
    for node in body.iter():
        above = _ancestors_within(node, body)
        if any(_is_note_marker(n) or n.tag in {"aside", "nav"} for n in [node, *above]):
            continue
        if node.tag in {"h2", "h3", "h4"}:
            sections.append({"heading": _text(node), "paragraphs": []})
        elif node.tag in {"p", "li"} and not any(a.tag in {"p", "li"} for a in above):
            text = _text(node, _is_note_marker)
            if text:
                sections[-1]["paragraphs"].append(text)
    sections = [s for s in sections if s["paragraphs"]]
    paragraphs = [p for s in sections for p in s["paragraphs"]]
    if not paragraphs:
        raise ValueError("statement body has no paragraphs")
    return {"title": title, "date": date, "number": number.group(0), "url": _canonical(root),
            "paragraphs": paragraphs, "sections": sections}


# RBA Board meeting schedules

def _meeting_days(label: str, year: int) -> tuple[str, str]:
    """Start and end dates (ISO) of a meeting written as '7\u20138 December', '31 July\u20131 August' or '5 March'."""
    m = re.fullmatch(rf"(\d{{1,2}})(?:\s+([A-Za-z]+))?\s*[{_DASHES}]\s*(\d{{1,2}})\s+([A-Za-z]+)", label)
    if m:
        end_month = _month(m.group(4))
        start_month = _month(m.group(2)) if m.group(2) else end_month
        start_year = year - 1 if start_month > end_month else year
        return _iso(start_year, start_month, m.group(1)), _iso(year, end_month, m.group(3))
    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)", label)
    if m:
        day = _iso(year, m.group(2), m.group(1))
        return day, day
    raise ValueError(f"unreadable meeting date {label!r}")


def board_meetings(html: str) -> list[dict]:
    """Monetary Policy Board meetings in every year the schedule page shows, oldest first, each as year, label (as
    printed), start_date, end_date and decision_date (ISO). The schedule lists meeting days only. decision_date is the
    meeting's final day, the day the Board announces its decision and publishes its statement."""
    root = _parse(html)
    meetings = []
    tables = 0
    for table in root.find_all("table"):
        headers = _header_cells(table)
        if not any("monetary policy board" in h for h in headers):
            continue
        caption = table.find("caption")
        year = re.search(r"\b(\d{4})\b", _text(caption)) if caption is not None else None
        if year is None:
            raise ValueError("meeting schedule table has no year in its caption")
        tables += 1
        col = _column(headers, "monetary policy board", required="Monetary Policy Board")
        for tr in _body_rows(table):
            cells = tr.elements("th", "td")
            if len(cells) <= col:
                continue
            label = _text(cells[col], _is_sup)
            if not label:
                continue
            start, end = _meeting_days(label, int(year.group(1)))
            meetings.append({"year": int(year.group(1)), "label": label, "start_date": start, "end_date": end,
                             "decision_date": end})
    if not tables:
        raise ValueError("page has no Monetary Policy Board meeting schedule table")
    if not meetings:
        raise ValueError("meeting schedule tables list no Monetary Policy Board meetings")
    return sorted(meetings, key=lambda m: m["start_date"])


# RBA schedule of releases


# ABS release calendar


# ABS latest release pages

def _field(root: _Node, label: str) -> str | None:
    """Text of the ABS page field whose label reads exactly as given."""
    for node in root.find_all(cls="field__label"):
        if _text(node).lower() == label.lower() and node.parent is not None:
            item = next((c for c in node.parent.elements() if "field__item" in c.classes), None)
            if item is not None:
                return _text(item)
    return None


def _period(text: str) -> tuple[str, int, int]:
    """(kind, year, month) for 'October 2026' (kind 'month'), 'September Quarter 2026' (kind 'quarter') or '2025-26'
    (kind 'financial_year', month 6 of the ending year)."""
    text = " ".join(text.split())
    if m := re.fullmatch(r"([A-Za-z]+)\s+quarter\s+(\d{4})", text, re.I):
        return "quarter", int(m.group(2)), _month(m.group(1))
    if m := re.fullmatch(r"([A-Za-z]+)\s+(\d{4})", text):
        return "month", int(m.group(2)), _month(m.group(1))
    if m := re.fullmatch(rf"(\d{{4}})\s*[{_DASHES}]\s*(\d{{2}})", text):
        return "financial_year", int(m.group(1)) + 1, 6
    raise ValueError(f"unrecognised reference period {text!r}")


def _period_at_end(text: str) -> str | None:
    m = re.search(rf"((?:{'|'.join(_MONTH_NAMES)})(?:\s+quarter)?\s+\d{{4}}|\d{{4}}[{_DASHES}]\d{{2}})\s*$", text,
                  re.I)
    return m.group(1) if m else None


def abs_release(html: str) -> dict:
    """An ABS release page as title, reference_period (such as 'October 2026' or 'September quarter 2026'),
    reference_period_text (as printed), period ('2026-10', '2026-Q3' or '2025-26'), frequency ('monthly',
    'quarterly' or 'annual'), release_date (ISO), next_release_date (ISO, None if not shown), next_release_title
    and url (canonical, None if absent). A month-named period is read as a quarter when the page's next or previous
    release is three months away."""
    root = _parse(html)
    h1 = root.find("h1", cls="abs-layout-title") or root.find("h1")
    if h1 is None or not _text(h1):
        raise ValueError("release page has no title")
    raw_period = _field(root, "Reference period")
    if not raw_period:
        raise ValueError("release page has no reference period")
    released = _field(root, "Released")
    if not released:
        raise ValueError("release page has no release date")

    future = []
    for item in root.find_all("li", cls="future-release"):
        text = _text(item)
        if m := re.search(r"Next Release\s+(\d{1,2}/\d{1,2}/\d{4})", text, re.I):
            name = item.find("span", cls="future-release")
            future.append((_date_numeric(m.group(1)), _text(name) if name is not None else text[m.end():].strip()))
    neighbours = [p for _, title in future[:1] if (p := _period_at_end(title))]
    neighbours += [p for n in root.find_all("span", cls="previous-release")[:1]
                   if (p := _period_at_end(_text(n)))]

    kind, year, month = _period(raw_period)
    if kind == "month":
        gaps = set()
        for other in neighbours:
            k, y, m = _period(other)
            if k in {"month", "quarter"}:
                gaps.add(abs((y * 12 + m) - (year * 12 + month)))
        if not gaps:
            raise ValueError(f"cannot tell whether {raw_period!r} is a month or a quarter: no next or previous release")
        gap = min(gaps)
        if gap == 3:
            kind = "quarter"
        elif gap == 12:
            kind = "year"
        elif gap != 1:
            raise ValueError(f"releases around {raw_period!r} are {gap} months apart")
    if kind == "quarter":
        if month % 3:
            raise ValueError(f"{raw_period!r} does not end a calendar quarter")
        label, period, frequency = f"{_MONTH_NAMES[month - 1]} quarter {year}", f"{year}-Q{month // 3}", "quarterly"
    elif kind == "month":
        label, period, frequency = f"{_MONTH_NAMES[month - 1]} {year}", f"{year}-{month:02d}", "monthly"
    elif kind == "year":
        label, period, frequency = f"{_MONTH_NAMES[month - 1]} {year}", str(year), "annual"
    else:
        label = period = f"{year - 1}-{year % 100:02d}"
        frequency = "annual"
    return {
        "title": _text(h1),
        "reference_period": label,
        "reference_period_text": raw_period,
        "period": period,
        "frequency": frequency,
        "release_date": _date_numeric(released),
        "next_release_date": future[0][0] if future else None,
        "next_release_title": future[0][1] if future else None,
        "url": _canonical(root),
        "key_statistics": abs_key_statistics(root),
        "commentary": abs_commentary(root),
    }


def abs_key_statistics(root: _Node) -> list[str]:
    """The release's Key statistics as the ABS wrote them, one sentence each. A bullet that continues a lead-in line
    (such as 'In seasonally adjusted terms, in November 2026:') is joined to it."""
    box = root.find("div", cls="field-key-statistics")
    body = box.find("div", cls="text-formatted") if box is not None else None
    if body is None:
        return []
    out: list[str] = []
    lead = ""
    for el in body.elements():
        if el.tag in {"ul", "ol"}:
            for li in el.elements("li"):
                item = _text(li)
                if item:
                    out.append(f"{lead} {item}".strip() if lead.endswith(":") else item)
        else:
            text = _text(el)
            if text.endswith(":"):
                lead = text
            elif text:
                lead = ""
                out.append(text)
    return [_sentence_case(t) for t in out]


def _sentence_case(t: str) -> str:
    return t[0].upper() + t[1:] if t else t


_HOUSEKEEPING = re.compile(r"important|survey impacts|changes in this issue|revisions|quality notes|value adjustments"
                          r"|confidential", re.I)


# A paragraph that describes the chart or table beside it, such as 'This chart shows the annual contributions ...'.
_DESCRIBES_GRAPHIC = re.compile(r"(this|the above|the following) (chart|graph|table|figure|map)s?\b", re.I)


def abs_commentary(root: _Node) -> list[dict]:
    """The release's own analysis: each headed paragraph in the sections before Data downloads, as section, heading
    and the first paragraph of text that isn't a description of a chart or table. Sections about survey, revision and quality notices are left out."""
    out = []
    for section in root.find_all("div", cls="abs-section"):
        title = section.find("h2")
        name = _text(title) if title is not None else ""
        if name.lower().startswith("data downloads"):
            break
        if _HOUSEKEEPING.search(name):
            continue
        for block in section.find_all("div", cls="abs-text-paragraph"):
            heading = block.find("h3") or block.find("h2")
            body = block.find("div", cls="text-formatted")
            paras = [t for p in (body.elements("p") if body is not None else []) if (t := _text(p))
                     and not _DESCRIBES_GRAPHIC.match(t)]
            if paras:
                out.append({"section": name, "heading": _text(heading) if heading is not None else name,
                            "text": paras[0]})
    return out


# Labour Force methodology

def _slug(label: str) -> str:
    words = re.sub(r"[^a-z0-9 ]", "", label.lower()).split()
    if words and words[0] == "total":
        words = words[1:]
    return "_".join(words)


def lf_sampling_error(html: str) -> dict:
    """The confidence intervals the Labour Force methodology page publishes for seasonally adjusted monthly
    movements: caption, from_period and to_period, confidence_level (such as 0.95), basis (the page's own note on how
    the intervals are calculated, None if absent), reference_period and url of the methodology page,
    standard_errors_file (the spreadsheet of standard errors, None if not linked) and movements, keyed by series
    ('employment', 'unemployment', 'unemployment_rate', 'participation_rate' and any others), each with label, change,
    lower, upper and unit ('persons' or 'percentage points')."""
    root = _parse(html)
    table = None
    for candidate in root.find_all("table"):
        if any("confidence interval" in h for h in _header_cells(candidate)):
            table = candidate
            break
    if table is None:
        raise ValueError("methodology page has no table with a confidence interval column")
    headers = _header_cells(table)
    i_ci = _column(headers, "confidence interval", required="confidence interval")
    i_change = next((i for i, h in enumerate(headers) if "change" in h or "movement" in h), None)
    if i_change is None:
        raise ValueError(f"confidence interval table has no change column (headers: {headers})")
    level = re.search(r"(\d+(?:\.\d+)?)\s*%", headers[i_ci])
    if level is None:
        raise ValueError(f"confidence interval header {headers[i_ci]!r} gives no confidence level")
    caption_node = table.find("caption")
    caption = _text(caption_node) if caption_node is not None else ""
    between = re.search(r"between\s+([A-Za-z]+\s+\d{4})\s+and\s+([A-Za-z]+\s+\d{4})", caption)

    movements = {}
    for tr in _body_rows(table):
        cells = tr.elements("th", "td")
        if len(cells) <= max(i_ci, i_change):
            continue
        label = _text(cells[0], _is_sup)
        change_text, interval = _text(cells[i_change], _is_sup), _text(cells[i_ci], _is_sup)
        bounds = re.fullmatch(r"(.+?)\s+to\s+(.+)", interval)
        if bounds is None:
            raise ValueError(f"unreadable confidence interval {interval!r} for {label!r}")
        unit = "percentage points" if re.search(r"pts?\b|%", change_text + interval) else "persons"
        movements[_slug(label)] = {"label": label, "change": _number(change_text), "lower": _number(bounds.group(1)),
                                   "upper": _number(bounds.group(2)), "unit": unit}
    for needed in ("employment", "unemployment_rate"):
        if needed not in movements:
            raise ValueError(f"confidence interval table has no row for {needed.replace('_', ' ')}")

    section = next((a for a in table.ancestors() if "abs-section" in a.classes), root)
    basis = next((t for p in section.find_all("p") if "confidence interval" in (t := _text(p)).lower()), None)
    url = _canonical(root)
    sheet = next((a for a in root.find_all("a") if a.attrs.get("href")
                  and re.search(r"standard errors? on level", a.attrs.get("aria-label", "") + " "
                                + a.attrs.get("data-filetitle", ""), re.I)), None)
    if sheet is None:
        sheet = next((a for a in root.find_all("a") if re.search(r"standard%20errors?_|standard errors?_",
                                                                  a.attrs.get("href", ""), re.I)), None)
    return {
        "caption": caption,
        "from_period": between.group(1) if between else None,
        "to_period": between.group(2) if between else None,
        "confidence_level": float(level.group(1)) / 100,
        "basis": basis,
        "reference_period": _field(root, "Reference period"),
        "url": url,
        "standard_errors_file": urljoin(url or "", sheet.attrs["href"]) if sheet is not None else None,
        "movements": movements,
    }


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\u201c\"])")
_EXPLAINER_END = re.compile(r"^(references|footnotes|endnotes|sign up for|follow us|affiliate sites)\b", re.I)


def explainer(html: str) -> dict:
    """An RBA explainer page as its title and the sentences of its main text, in order. Text in navigation,
    footers, figure captions and tables is left out, and reading stops at the references or footnotes."""
    root = _parse(html)
    body = root.find(id="content") or root.find("main") or root
    h1 = body.find("h1") or root.find("h1")
    title = _text(h1) if h1 is not None else ""
    if not title:
        raise ValueError("explainer page has no title")
    skip = {"nav", "footer", "aside", "figure", "figcaption", "table", "form"}
    sentences: list[str] = []
    for node in body.iter():
        if node.tag in ("h2", "h3", "h4") and _EXPLAINER_END.match(_text(node)):
            break
        if node.tag not in ("p", "li") or any(a.tag in skip | {"p", "li"} for a in _ancestors_within(node, body)):
            continue
        text = _text(node, _is_sup)
        if len(text) < 40:
            continue
        sentences += [t.strip() for t in _SENTENCE_END.split(text) if t.strip()]
    if not sentences:
        raise ValueError("explainer page has no text")
    return {"title": title, "sentences": sentences}


# ------------------------------------------------------------------ commodity releases

def _content(root: _Node) -> _Node:
    """The main content of a page: its main element, or the element the skip link points to."""
    return root.find("main") or root.find(id="content") or root.find(id="main-content") or root


def _page_date(node: _Node) -> str:
    """The first date the content shows, from a time element or from the text."""
    time = node.find("time")
    if time is not None and re.match(r"\d{4}-\d{2}-\d{2}", time.attrs.get("datetime", "")):
        return time.attrs["datetime"][:10]
    return _date_words(_text(node))


def _blocks(node: _Node) -> list[tuple[str, str]]:
    """Headings and paragraphs of a content area in order, as ("h", text) or ("p", text). List items count as
    paragraphs. Navigation, asides, forms and footnote markers are left out."""
    out = []
    for n in node.iter():
        above = _ancestors_within(n, node)
        if any(a.tag in {"nav", "aside", "form", "header", "footer"} for a in [n, *above]):
            continue
        if n.tag in {"h2", "h3", "h4"}:
            out.append(("h", _text(n)))
        elif n.tag in {"p", "li"} and not any(a.tag in {"p", "li"} for a in above):
            text = _text(n, _is_note_marker)
            if text:
                out.append(("p", text))
    return out


def latest_icp_url(index_html: str, base: str) -> str | None:
    """The newest monthly Index of Commodity Prices release linked from an index page, such as .../2026/icp-1126.html."""
    found = {(int(y), int(m)): urljoin(base, href)
             for href, m, y in re.findall(r'href="([^"]*icp-(\d{2})(\d{2})\.html)"', index_html)}
    return found[max(found)] if found else None


def icp_year_urls(index_html: str, base: str) -> list[str]:
    """The yearly release lists linked from the Index of Commodity Prices page, newest first."""
    years = {int(y): urljoin(base, href) for href, y in
             re.findall(r'href="([^"]*/commodity-prices/(\d{4})/(?:index\.html)?)"', index_html)}
    return [years[y] for y in sorted(years, reverse=True)]


def icp_release(html: str) -> dict:
    """A monthly Index of Commodity Prices release: title, date (ISO) and paragraphs, in order. Only paragraphs about
    the index are kept, so links to related pages are left out."""
    root = _parse(html)
    h1 = root.find("h1")
    title = _text(h1, lambda n: "page-title-prefix" in n.classes) if h1 is not None else ""
    if not re.search(r"commodity prices", title, re.I):
        raise ValueError(f"not an Index of Commodity Prices release: {title!r}")
    body = _content(root)
    paragraphs = [t for kind, t in _blocks(body) if kind == "p" and re.search(r"\bindex\b|per cent", t, re.I)]
    if not paragraphs:
        raise ValueError("release has no paragraphs about the index")
    return {"title": title, "date": _page_date(body), "paragraphs": paragraphs}


def req_editions(base: str, today: dt.date, quarters: int = 5) -> list[str]:
    """Addresses of the Resources and Energy Quarterly editions that could be the latest, newest first. Editions are
    published each March, June, September and December at the publication page's address plus '-<month>-<year>'.
    The publication page itself links no editions, so the newest one that exists is found by trying these in turn."""
    y, m = today.year, today.month - today.month % 3
    if m == 0:
        y, m = y - 1, 12
    out = []
    for _ in range(quarters):
        out.append(f"{base.rstrip('/')}-{dt.date(y, m, 1).strftime('%B').lower()}-{y}")
        y, m = (y - 1, 12) if m == 3 else (y, m - 3)
    return out


def req_overview(html: str) -> dict:
    """The overview of a Resources and Energy Quarterly edition: title, date (ISO) and the overview's paragraphs."""
    root = _parse(html)
    h1 = root.find("h1")
    title = _text(h1) if h1 is not None else ""
    if not re.search(r"resources and energy quarterly", title, re.I):
        page = root.find("title")
        raise ValueError(f"not a Resources and Energy Quarterly edition: heading {title!r}, page title "
                         f"{_text(page) if page is not None else ''!r}, {len(html)} characters")
    body = _content(root)
    paragraphs, inside = [], False
    for kind, text in _blocks(body):
        if kind == "h":
            if inside:
                break
            inside = bool(re.match(r"(\d+(\.\d+)*\.?\s*)?overview\b", text.strip(), re.I))
        elif inside:
            paragraphs.append(text)
    if not paragraphs:
        heads = [t for k, t in _blocks(body) if k == "h"][:8]
        raise ValueError(f"edition page has no Overview section; its headings are {heads}")
    return {"title": title, "date": _page_date(body), "paragraphs": paragraphs}
