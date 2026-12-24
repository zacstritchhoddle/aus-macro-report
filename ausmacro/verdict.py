"""Sets the latest data beside an official sentence.

For each quoted sentence this finds the indicator it is about, reads what kind of claim it makes (a forecast, a
direction of change, a level against the inflation target, or a figure) and checks that claim against the latest
data. The rules are deliberately narrow: a sentence the data cannot settle is labelled as such rather than guessed at.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import re
from dataclasses import dataclass

from . import story
from .data import Data, Series, freq, shift, target_band
from .quotes import Quote

# Indicator names as the documents write them, most specific first. "growth" series are read as a rate of growth,
# so "rose" means the value is above zero, and "slowed" or "picked up" means the rate went down or up. "level"
# series are read as a level, so "rose" means the value went up. "index" names a price or wage index whose series
# here is its year-ended growth: "the CPI rose 4.9%" or "wages grew 3.5%" says the index went up by that much, so it
# is read as a rate of growth when the figure is the latest value, and is not judged without one. Followed by
# "inflation" or "growth" ("CPI inflation", "WPI growth"), or after "growth in" ("growth in wages"), the name is read
# as a level of that rate, and so is a name whose figure is written as where the rate went to or stands at ("the
# trimmed mean fell to 3.8 per cent").
SUBJECTS: list[tuple[str, str, str]] = [
    (r"\btrimmed mean\b", "cpi_m_999902", "index"),
    (r"\bweighted median\b", "cpi_m_999903", "index"),
    (r"\bunderlying inflation\b", "cpi_m_999902", "level"),
    (r"\bcpi\b|\bconsumer price index\b", "cpi_m_10001", "index"),
    (r"\bheadline inflation\b|\binflation\b", "cpi_m_10001", "level"),
    (r"\bunemployment rate\b", "unemployment_rate", "level"),
    (r"\bemployment[- ]to[- ]population\b", "employment_to_population", "level"),
    (r"\bparticipation rate\b", "participation_rate", "level"),
    (r"\breal wages?\b", "real_wpi", "growth"),
    (r"\bwage price index\b|\bwpi\b", "wpi", "index"),
    (r"\bwages\b", "wpi", "index"),
    (r"\blabour costs\b", "wpi", "level"),
    (r"\bhousehold saving\b", "saving_ratio", "level"),
    (r"\bterms of trade\b", "tot", "level"),
    (r"\bbusiness investment\b", "business_investment_q", "growth"),
    (r"\bhours worked\b", "hours_q", "growth"),
    (r"\bowner[- ]occupier loan", "new_loans_owner_occupier_q", "growth"),
    (r"\binvestor loan", "new_loans_investor_q", "growth"),
    (r"\bloan commitments\b", "new_loans_q", "growth"),
    (r"\bcurrent account\b", "current_account", "balance"),
    (r"\bbalance on goods\b", "goods_balance", "balance"),
    (r"\bgdp\b|\bgross domestic product\b|\bthe australian economy\b|\beconomic growth\b", "gdp_q", "growth"),
    (r"\bcash rate\b", "cash_rate", "level"),
]

# Australian states, territories and capitals: a figure for one is not the national figure.
_STATES = (r"new south wales|nsw|victoria|queensland|south australia|western australia|tasmania|northern territory|"
           r"act|australian capital territory|sydney|melbourne|brisbane|perth|adelaide|hobart|darwin|canberra")
_ECONOMIES = (r"us|u\.s\.|american|uk|u\.k\.|british|canadian|chinese|european|euro area|japanese|indian|german|"
              r"new zealand|overseas|foreign")

# Words that, next to an indicator's name, make it another measure or another economy: 'youth unemployment rate',
# 'services inflation', 'unit labour costs', 'inflation expectations', 'GDP per capita', 'growth in our major
# trading partners'. A name that is the object of a share or a contribution ('33.2 per cent of GDP', 'contributing
# 0.8ppt to GDP growth') is not what the sentence is about either. A name so qualified is not taken as the subject.
QUALIFIED_BEFORE = re.compile(
    rf"\b((?:{_STATES}|{_ECONOMIES})(?:'s)?|"
    r"youth|male|female|regional|unit|services|goods|rents?|rental|housing|house|dwelling|food|imported|global|world|wage|cyclical|structural|private|public|"
    r"sector|core|electricity|energy|fuel|insurance|(?:non-)?tradables?|market|(?:non-)?mining|"
    r"(?:import|export|producer) prices?|"
    r"nominal|in nominal terms,?|monthly|per cent of|share of|relative to|"
    r"(?:contribut|detract|subtract)\w*(?:\s+\S+){0,4}?\s+(?:to|from))(?:\s+prices?)?\s+$")
# After the name, with 'growth' or 'rates' between ('GDP growth in the United States', 'inflation rates in many
# advanced economies').
QUALIFIED_AFTER = re.compile(
    r"^\s*(?:(?:growth|rates?)\s+)?(expectations|pressures|per (?:capita|person|hour)|abroad|and services|"
    r"(?:implicit price )?deflator|\(?ipd\b|"
    r"excluding|for (?:men|women|males|females|young(?:er)? people|youth)\b|"
    r"in (?:(?:the|market)\s+)?(?:services|goods|rents?|(?:non-)?tradables?)\b|in the (?:public|private) sector\b|"
    r"in (?:many|other|advanced|major|some|most|australia's|china|the us|the united states|the euro area|europe|"
    r"japan)\b|of (?:our |australia's )?(?:major )?trading partners)")
# Another economy named anywhere in the clause that names the indicator: 'Inflation has fallen in many advanced
# economies', 'GDP growth in China slowed', 'overseas inflation'. The Index of Commodity Prices measures world prices,
# so a place named beside it is not another measure, and it is not read this way.
ELSEWHERE = re.compile(
    r"\b(?:in|across|among|for)\s+(?:many|other|advanced|major|most|some|emerging|developed|several)\b[^.;]*?"
    r"\beconom(?:y|ies)\b|"
    r"\b(?:advanced|emerging|developed|other|overseas|foreign|major)\s+economies\b|"
    r"\bin (?:china|the us|the u\.s\.|the united states|the uk|the united kingdom|the euro area|the eurozone|europe|"
    r"japan|india|new zealand|canada|asia|east asia|the region|regional areas)\b|"
    rf"\bin (?:the )?(?:{_STATES})\b|"
    r"\b(?:our |australia's |australia\u2019s )?(?:major )?trading partners\b|"
    r"\b(?:overseas|abroad|offshore|internationally|globally|worldwide|around the world|in other countries|"
    r"elsewhere)\b")
# Qualifiers that name the measure the series already is (the loan commitments series are for housing, and business
# investment is the ABS's 'Total private business investment'), and qualifiers that make another measure of only
# some series: hours worked are monthly only in the Labour Force survey, which the hours series here is not; GDP here
# is in chain volumes, so nominal GDP is another measure, while the Wage Price Index measures nominal wages.
QUALIFIER_FITS = {"new_loans_q": {"housing", "excluding"}, "new_loans_owner_occupier_q": {"housing", "excluding"},
                  "new_loans_investor_q": {"housing", "excluding"}, "business_investment_q": {"private"}}
QUALIFIER_ONLY = {"monthly": {"hours_q"}, "and services": {"goods_balance"}, "nominal": {"gdp_q"},
                  "in nominal terms": {"gdp_q"}, "in nominal terms,": {"gdp_q"}}


# A noun that governs the indicator's name and is what the sentence is really about: 'risks to inflation have eased',
# 'the rise in the unemployment rate has slowed'. 'Growth in' is not one: it names the rate itself.
GOVERNED = re.compile(
    r"\b(?:risks?|uncertaint(?:y|ies)|concerns?|progress|outlook|effects?|impacts?|pressures?|increases?|rises?|"
    r"declines?|falls?|decreases?|reductions?|slowdown|slowing|easing|pick-?up)\s+(?:to|about|on|in|for|of|from|with)\s+"
    r"(?:(?:the|both|headline|annual)\s+)*$", re.I)


def _clause_before(before: str) -> str:
    """The words of the name's own clause that come before it."""
    cuts = list(re.finditer(r",|;|\.\s|\band\b|\bbut\b|\bwhile\b|\bwhich\b|\bwhereas\b", before))
    return before[cuts[-1].end():] if cuts else before


def _qualified(key: str, before: str, after: str) -> bool:
    """True when a word next to the name makes it another measure than the series, or the name's clause names
    another economy."""
    if not ICP_CHANGE.fullmatch(key):
        if ELSEWHERE.search(_clause_before(before) + " " + predicate(after, 0)):
            return True
        # 'In the United States, inflation has fallen': a place that opens the sentence covers the clause after it.
        opening, comma, rest = before.partition(",")
        if comma and not rest.strip() and ELSEWHERE.match(opening.strip()):
            return True
    for m in (QUALIFIED_BEFORE.search(before), QUALIFIED_AFTER.match(after)):
        if not m:
            continue
        word = m.group(1)
        if word in QUALIFIER_FITS.get(key, set()):
            continue
        if word in QUALIFIER_ONLY and key not in QUALIFIER_ONLY[word]:
            continue
        return True
    return False


# Sources whose changes are calculated here from rounded index levels, so a change can differ from the one the
# publisher's release states. How far it can differ is worked out from the places the levels are published to.
ROUNDED_LEVELS = {"rba_commodity_prices"}
# How a change series calculated from index levels is named after its levels, and how many periods it spans.
LEVELS_OF = re.compile(r"icp_([my])_(.+)")
LAGS = {"m": 1, "y": 12}

# In the commodities section 'the index' is the RBA's Index of Commodity Prices, which the RBA reports in SDR terms
# unless it says otherwise, and over the month unless the clause says over the year: an index or subindex named
# with 'over the past year' or 'in Australian dollar terms' is read on its annual or Australian dollar series.
# Export groups are shown for context only: the documents speak of financial years or single commodities, which the
# ABS's monthly groups don't measure exactly.
COMMODITY_SUBJECTS: list[tuple[str, str, str]] = [
    (r"spot prices", "icp_m_AIS_SDR", "growth"),
    (r"australian dollar terms|a\$ terms", "icp_m_AI_AD", "growth"),
    (r"\bthe index\b|commodity prices", "icp_m_AI_SDR", "growth"),
    (r"non-rural", "icp_m_NR_SDR", "growth"),
    (r"(?<!non-)\brural\b", "icp_m_RC_SDR", "growth"),
    (r"base metals", "icp_m_BM_SDR", "growth"),
    (r"bulk commodities", "icp_m_BC_SDR", "growth"),
    (r"iron ore|metal ores", "exports_1400", "context"),
    (r"\bcoal\b", "exports_1450", "context"),
    (r"\blng\b|\bgas\b|mineral fuels", "exports_1500", "context"),
    (r"\bgold\b", "exports_1900", "context"),
    (r"\bmetals\b", "exports_1550", "context"),
    (r"export earnings|export values", "exports_1000", "context"),
]
ICP_CHANGE = re.compile(r"icp_([my])_(.+)_(SDR|AD)")
OVER_YEAR = re.compile(r"\bover the (?:past |last )?(?:year|12 months|twelve months)\b|\byear-ended\b")
AUD_TERMS = re.compile(r"\baustralian dollar terms\b|\ba\$ terms\b")
SDR_TERMS = re.compile(r"\bsdr terms\b")

# 'As expected, GDP grew' reports an outcome, and 'higher than forecast' compares with one; neither is a forecast.
FORECAST = re.compile(r"(?<!than )(?<!previously )(?<!as )\b(expects?|expected|forecasts?|projections?|projected|will|"
                      r"is set to|are set to|outlook|anticipated|likely to|by the end of|next year|in coming)\b", re.I)
# An outcome set against a forecast ('in line with the May forecasts', 'lower than had been expected') or against how
# the outlook has changed. These words are not themselves a forecast.
AGAINST_FORECAST = re.compile(
    r"\b(?:than|in line with|consistent with|above|below|relative to|compared with)\s+"
    r"(?:(?!(?:is|are|be|will)\b)[\w'\u2019-]+\s+){0,5}?(?:forecasts?|projections?)\b"
    r"|\bthan\s+(?:(?:was|were|had|been|previously)\s+)+(?:expected|anticipated|forecast|projected)\b"
    r"|\b(?:improvement|deterioration|change) in the outlook\b"
    r"|\boutlook for [^,.;]*?(?= has\b| have\b)", re.I)
TREND = re.compile(r"\btrend terms\b", re.I)
SIZE = re.compile(r"\b(widened|narrowed|larger|smaller)\b", re.I)
CAUSE = re.compile(r"\b(because|reflecting|reflects|driven by|due to|as a result of|weighing on|weigh on|"
                   r"supported by|caused by|led by)\b", re.I)
UP = re.compile(r"\b(rose|risen|rise|rising|increased|increase|higher|grew|growth in|up|strengthened|"
                r"accelerated|picked up|widened)\b", re.I)
DOWN = re.compile(r"\b(fell|fallen|fall|falling|declined|decreased|decrease|lower|eased|easing|weakened|softening|"
                  r"softened|slowed|slowing|contracted|narrowed|moderated)\b", re.I)
# 'Remained' and 'held' say there was no change only when a figure or a word such as 'steady' follows, or nothing:
# 'remained at 4.3 per cent', but not 'remained low'.
FLAT = re.compile(r"\b(?:unchanged|steady|stable|(?:remained|held)(?=\s*(?:$|[.,;(]|(?:in|over|during)\b|"
                  r"(?:(?:at|around|near|about|close to)\s+)+\d)))", re.I)
# 'Remained higher', 'remains strong': where the indicator stood, not a move.
STATE = re.compile(r"\bremain(?:s|ed|ing)?\s+(?:\w+\s+)?(?:higher|lower|up|down|stronger|weaker)\b", re.I)
# A denied claim ('has not risen', 'no longer elevated') is not the claim, nor always its opposite, so it is not judged.
DENIED = re.compile(r"\b(?:not(?! only\b)|no longer|never|neither|nor|without|yet to|fail(?:s|ed)? to)\b|n['\u2019]t\b",
                    re.I)
# Words for a change in the pace of growth, read against the change in a growth rate rather than its sign.
FASTER = re.compile(r"\b(accelerated|accelerating|picked up|picking up|quickened|faster)\b", re.I)
SLOWER = re.compile(r"\b(slowed|slowing|slower|eased|easing|moderated|moderating)\b", re.I)
# A pace word with its figure straight after it ('eased 2.0%', 'picked up by 0.4 per cent') states the change itself,
# so its sign is read, not the pace, unless the subject is the rate of growth itself (see _pace).
PACE_WITH_FIGURE = re.compile(r"\b(?:accelerated|picked up|quickened|slowed|eased|moderated)\s+(?:by\s+)?"
                              r"-?\d+(?:\.\d+)?\s*(?:%|per\s*cent\b)", re.I)
# A comparison with a forecast or an earlier time says nothing about the latest move: 'higher than expected',
# 'inflation is higher and activity lower than forecast', 'higher than a year earlier'.
COMPARED = re.compile(r"\b(?:higher|lower|stronger|weaker|faster|slower|more|less|larger|smaller)\b[^.,;]*?\bthan\b"
                      r"[^.,;]*?\b(?:expected|forecasts?|projections?|anticipated|projected|previously|(?:a|one|two|three|four|five|six|\d+) "
                      r"(?:weeks?|months?|quarters?|years?) (?:earlier|ago)|(?:it|they) (?:was|were)|prior to|"
                      r"before)\b", re.I)
# A possibility is not a claim about the data. 'may' is the verb only in lower case; 'May' is the month.
HYPOTHETICAL = re.compile(r"(?i:\b(?:scenarios?|could|might|if)\b)|\bmay\b")
# A claim over a span of periods ('several times this year', 'since June', 'in recent months') is not about the latest
# one-period move.
SPAN = re.compile(r"\b(?:this year|so far|twice|(?:several|many|two|three|four|five|a number of) times|since|"
                  r"(?:in|over|during) recent (?:weeks|months|quarters|years)|"
                  r"(?:in|over|during) (?:the )?(?:past|last|recent) (?:[\w-]+ ){1,3}(?:weeks|months|quarters|years)|"
                  r"(?:weeks?|months?|quarters?|years?) ago|prior to|from (?:its|their|the) (?:[\w-]+ )?(?:peak|trough|"
                  r"high|low)|(?:first|second) half of|"
                  r"(?:in|over|during|through|throughout|late|early|start of|end of) (?:19|20)\d{2}(?!-))\b", re.I)
# A move over a year. It is the latest move of a rate that is itself over the year, but not of a level or of a
# quarterly rate, whose latest move is over one month or quarter.
YEAR_SPAN = re.compile(r"\bover the (?:past |last )?(?:year|12 months|twelve months)\b|"
                       r"\bin the (?:past |last )?(?:year|12 months|twelve months)\b", re.I)
# 'over the past year' speaks of the time before now, even of a rate that is itself over the year.
PAST_YEAR = re.compile(r"\bthe (?:past|last) (?:year|12 months|twelve months)\b", re.I)
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December")
# A month or quarter named in a sentence, with its year when it gives one. Month names are matched with their capital.
# A month that names a meeting or a document ('At its November meeting', 'the November Statement's forecasts', 'the
# May Budget') is not the period a claim is about.
NAMED_PERIOD = re.compile(rf"\b(?:the\s+)?({'|'.join(_MONTH_NAMES)})(\s+quarter)?"
                          rf"(?!(?:\s+quarter)?(?:\s+(?:19|20)\d{{2}})?\s+(?i:(?:board\s+)?(?:meetings?|statements?|"
                          rf"smp|budgets?|board|minutes|decisions?|forecasts?|projections?|outlook|update|"
                          rf"myefo|mid-year)\b))"
                          rf"(?:\s+((?:19|20)\d{{2}})\b)?")
ELEVATED = re.compile(r"\b(elevated|too high|above (the )?(levels consistent with the )?(inflation )?target)\b", re.I)
# A claim about where inflation sits against the target band, read once any range of figures has been taken out.
BAND = re.compile(r"\b(within|inside|above|below)\s+(?:the\s+)?(?:(?:rba's|bank's|inflation|medium-term)\s+)*"
                  r"target\b", re.I)
BAND_WORD = {"within": "within", "inside": "within", "above": "above", "below": "below"}
BALANCE_KIND = re.compile(r"\b(deficit|surplus)\b", re.I)
_NUM = r"\d+(?:\.\d+)?\s*[¼½¾]?"
_UNIT = r"\s*(?:%|per\s*cent)"
# A year ("over 2025 to 2.6 per cent") is never the first number of a range.
_NOT_YEAR = r"(?!(?:19|20)\d{2}\b)"
# A range such as '2–3 per cent' or 'between 2 and 3 per cent', and a figure that names a target ('the 2.5 per cent
# target'), are not statements of where an indicator is. 'from 4.3 to 4.9 per cent' and 'by 0.1 to 4.9 per cent'
# are a change, not a range.
RANGE = re.compile(rf"(?:\bbetween\s+{_NUM}(?:{_UNIT})?\s+and\s+{_NUM}{_UNIT}"
                   rf"|(?<![\d.]){_NUM}(?:{_UNIT})?\s*(?:–|—|-)\s*{_NUM}{_UNIT}"
                   rf"|(?<!from )(?<!by )(?<![\d.–—\-]){_NOT_YEAR}{_NUM}(?:{_UNIT})?\s+to\s+{_NUM}{_UNIT}"
                   rf"|(?<![\d.]){_NUM}{_UNIT}(?=\s+(?:inflation\s+)?target\b))", re.I)
FIGURE = re.compile(r"(-?\d+(?:\.\d+)?)\s*([¼½¾])?\s*(?:%|per cent)")
FRACTION = {"¼": 0.25, "½": 0.5, "¾": 0.75}


@dataclass(frozen=True)
class Verdict:
    kind: str  # "consistent", "inconsistent", "forecast" or "context"
    text: str
    series: str | None = None

    @property
    def label(self) -> str:
        return {"consistent": "Matches the data", "inconsistent": "Not what the latest data show",
                "forecast": "A forecast: not testable yet", "context": "Latest data"}[self.kind]


def subject(text: str, d: Data, section: str | None = None) -> tuple[Series, str, int] | None:
    """The first indicator the sentence names, how to read it, and where its name ends in the sentence. A name
    qualified as another measure is passed over."""
    found = _subject(text, d, section)
    return found and (found[0], found[1], found[3])


def _subject(text: str, d: Data, section: str | None) -> tuple[Series, str, int, int] | None:
    """As subject, with where the name starts as well as where it ends."""
    low = text.lower().replace("\u2019", "'")
    hits = []
    for pattern, key, mode in (COMMODITY_SUBJECTS if section == "commodities" else []) + SUBJECTS:
        for m in re.finditer(pattern, low):
            k = _commodity_key(key, low, m.start(), m.end())
            if k in d.series and not _qualified(key, low[: m.start()], low[m.end():]):
                hits.append((m.start(), m.end(), k, mode))
                break
    if not hits:
        return None
    start, end, key, mode = min(hits, key=lambda h: h[0])
    if mode == "index" and (re.match(r"\s*(?:\([^)]*\)\s*)?(?:inflation|growth)\b", low[end:])
                            or re.search(r"\b(?:inflation|growth) in (?:the )?$", low[:start])):
        mode = "level"
    return d.series[key], mode, start, end


def names_rate(text: str, end: int) -> bool:
    """Whether the subject whose name ends at end is a rate of growth ('GDP growth', 'growth in GDP', 'economic
    growth') rather than the measure that grows ('GDP')."""
    low = text.lower()
    return bool(low[:end].endswith("growth") or re.match(r"\s*(?:\([^)]*\)\s*)?growth\b", low[end:])
                or re.search(r"\bgrowth (?:in|of)\b", _clause_before(low[:end])))


def _commodity_key(key: str, low: str, start: int, end: int) -> str:
    """An Index of Commodity Prices change read over the span and in the currency the name's clause gives: 'over
    the past year' is the annual change, 'in Australian dollar terms' the change in Australian dollars."""
    icp = ICP_CHANGE.fullmatch(key)
    if not icp:
        return key
    clause = low[:start] + predicate(low, end)
    span = "y" if OVER_YEAR.search(clause) else icp.group(1)
    cur = "AD" if AUD_TERMS.search(clause) else ("SDR" if SDR_TERMS.search(clause) else icp.group(3))
    return f"icp_{span}_{icp.group(2)}_{cur}"


def predicate(text: str, start: int) -> str:
    """What the sentence says about its subject: the words after the subject's name, up to the end of the clause."""
    rest = text[start:]
    cut = re.search(r",|;|\.\s|\band\b|\bbut\b|\bwhile\b|\bwhich\b", rest)
    return rest[: cut.start()] if cut else rest


def without_ranges(text: str) -> str:
    """The text with ranges of figures, such as the '2–3 per cent' of a target band, and figures that name a target
    taken out."""
    def cut(m: re.Match) -> str:
        # "rose 0.1 to 4.9 per cent" is a move and a level, not a range.
        before = text[: m.start()].split()
        return m.group(0) if before and before[-1].lower() in MOVE_WORDS else " "
    return re.sub(r"\s{2,}", " ", RANGE.sub(cut, text))


# Words after which "X to Y per cent" is a move of X to a level of Y.
MOVE_WORDS = {"rose", "fell", "increased", "decreased", "grew", "declined", "eased", "edged", "up", "down", "climbed",
              "dropped", "lifted", "lowered", "raised", "cut", "from", "by"}


def figures(text: str) -> list[tuple[float, int]]:
    """Per cent figures a sentence states as a value, with the decimal places they are written to. 5¼ per cent is
    (5.25, 2). The ends of a range and a figure that names a target are not stated values."""
    out = []
    for m in FIGURE.finditer(without_ranges(text)):
        v = float(m.group(1))
        dp = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
        if m.group(2):
            v += FRACTION[m.group(2)]
            dp = 2
        out.append((v, dp))
    return out


def band_claim(text: str) -> str | None:
    """'above', 'below' or 'within' when the text says where inflation sits against the target, else None."""
    plain = without_ranges(text)
    m = BAND.search(plain)
    if m:
        return BAND_WORD[m.group(1).lower()]
    return "above" if ELEVATED.search(plain) else None


def release_of(s: Series, d: Data):
    """The ABS release page for the series' source, or None."""
    release = d.registry[s.source].get("release") if s.source in d.registry else None
    return d.releases.get(release) if release else None


def latest_text(s: Series, mode: str) -> str:
    if mode == "growth":
        return f"{story.mid(s.name)} {_growth_words(s, s.latest)}"
    if mode == "balance":
        return f"{story.mid(s.name)} was {story.balance(s.last)} in {story.period(s.latest)}"
    if mode == "context" and s.unit == "$m":
        text = f"{story.mid(s.name)} came to {story.money(s.last)} in {story.period(s.latest)}"
        ago = s.year_ago()
        if ago:
            change = s.diff(ago, s.latest)
            text += f", {story.pct(abs(change))} {'more' if change > 0 else 'less'} than a year earlier"
        return text
    text = story.moved(s, name=story.phrase(s))
    # A note on the latest period, such as a month not yet over or a level taken from the table of decisions.
    return f"{text} ({s.notes[s.latest]})" if s.latest in s.notes else text


def _growth_words(s: Series, p: str) -> str:
    """'grew 0.3% in the September quarter 2026', judged at the places the value is shown to, so 0.04 'was flat'."""
    v = s.rounded(s.values[p])
    word = "grew" if v > 0 else ("fell" if v < 0 else "was flat")
    when = f"over the year to {story.period(p)}" if s.basis.startswith("year-ended") else f"in {story.period(p)}"
    return f"{word} {story.pct(abs(v), s.decimals)} {when}" if v else f"was flat {when}"


def claimed_direction(text: str) -> int | None:
    up, down, flat = bool(UP.search(text)), bool(DOWN.search(text)), bool(FLAT.search(text))
    if flat and not (up or down):
        return 0
    if up != down:
        return 1 if up else -1
    return None


def period_end(p: str) -> dt.date:
    """The last day of a period: 2026-10, 2026-Q3 or 2026-12-17."""
    if "-Q" in p:
        y, q = p.split("-Q")
        y, m = int(y), int(q) * 3
    elif len(p) == 7:
        y, m = int(p[:4]), int(p[5:])
    else:
        return dt.date.fromisoformat(p)
    return dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)


def period_start(p: str) -> str:
    """The first day of a period, as an ISO date: 2026-10, 2026-Q3 or 2026-12-17."""
    if "-Q" in p:
        y, q = p.split("-Q")
        return f"{y}-{(int(q) - 1) * 3 + 1:02d}-01"
    return f"{p}-01" if len(p) == 7 else p


def as_at(s: Series, d: Data, date: str | None) -> tuple[Series, str]:
    """The series as it stood when a document was published, and how that is known:

    'latest' when every value had been published by the document's date (or the document gives no date); 'then'
    when values published after the document have been dropped; 'unknown' when the data cannot show which values
    were out, and the whole series is returned only to be shown.

    A series with no release page to date it by, such as the RBA's cash rate target and Index of Commodity Prices,
    is taken as it stood up to the document's month: later months had not begun when it was written. The month's
    own value stays, since a decision announced on the document's day takes effect within it.

    The time from the end of a period to its release is read from the release page, and is used only when the page
    is for the series' latest period. When the page and the series are on different periods (one of them has not yet
    been updated) or the page gives no date, which values were out cannot be confirmed."""
    r = release_of(s, d)
    if r is None:
        if not date:
            return s, "latest"
        kept = {p: v for p, v in s.values.items() if period_start(p) <= date}
        if len(kept) == len(s.values):
            return s, "latest"
        return (dataclasses.replace(s, values=kept), "then") if len(kept) >= 2 else (s, "unknown")
    if not date:
        # An undated document is judged on the latest data, unless the data are behind their own release page.
        try:
            behind = freq(r.period) == freq(s.latest) and period_end(s.latest) < period_end(r.period)
        except ValueError:
            behind = False
        return s, ("unknown" if behind else "latest")
    if not r.release_date:
        return s, "unknown"
    try:
        page_end, data_end = period_end(r.period), period_end(s.latest)
    except ValueError:
        return s, "unknown"
    if r.release_date <= date:
        # The page's period was out by the date, and every earlier period with it.
        # Data behind the page (their read failed or is yet to update) may lack what the document spoke of.
        same = freq(r.period) == freq(s.latest)
        return (s, "latest") if (data_end == page_end if same else data_end <= page_end) else (s, "unknown")
    if data_end != page_end or not s.previous:
        return s, "unknown"
    lag = dt.date.fromisoformat(r.release_date) - data_end
    cutoff = dt.date.fromisoformat(date)
    kept = {p: v for p, v in s.values.items() if period_end(p) + lag <= cutoff}
    return (dataclasses.replace(s, values=kept), "then") if len(kept) >= 2 else (s, "unknown")


def _day(date: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat(date[:10]) if date else None
    except ValueError:
        return None


def _named(text: str, s: Series, date: str | None = None) -> tuple[set[str], bool]:
    """The periods of the series' own frequency a text names, and whether it names a period of another frequency.
    A month or quarter named without a year is the latest such period that had begun by the document's date, whether
    or not the series has it (one it lacks is named with an unknown year, so the claim is not judged): a document
    never speaks of a month a year or more before it by its name alone. Without a date, it is the latest such period
    in the series."""
    f = freq(s.latest)
    found, other = set(), False
    for m in NAMED_PERIOD.finditer(text):
        month = _MONTH_NAMES.index(m.group(1)) + 1
        quarter = bool(m.group(2))
        if (quarter and month % 3) or (f == "Q") != quarter or f not in ("M", "Q"):
            other = True
            continue
        tail = f"Q{month // 3}" if quarter else f"{month:02d}"
        if m.group(3):
            found.add(f"{m.group(3)}-{tail}")
        elif _day(date):
            on = _day(date)
            year = on.year if period_start(f"{on.year}-{tail}") <= on.isoformat() else on.year - 1
            p = f"{year}-{tail}"
            found.add(p if p in s.values else f"?-{tail}")
        else:
            same = [p for p in s.values if p.endswith(tail) and p <= s.latest]
            found.add(same[-1] if same else f"?-{tail}")
    return found, other


def _upto(s: Series, p: str) -> Series:
    return dataclasses.replace(s, values={k: v for k, v in s.values.items() if k <= p})


def spans(text: str, s: Series, mode: str) -> bool:
    """Whether a claim covers a longer time than the series' latest one-period move."""
    if SPAN.search(text):
        return True
    if mode != "index" and not s.basis.startswith("year-ended"):  # an index is always read on its year-ended growth
        return bool(YEAR_SPAN.search(text))
    # An annual rate read as a level moves from one month or quarter to the next: 'inflation has eased over the past
    # year' is about more than that, while 'inflation was 4.9 per cent over the year to October' only names the rate.
    return mode == "level" and bool(PAST_YEAR.search(text))


def judged_on(text: str, s: Series, date: str | None = None, mode: str = "level") -> Series | None:
    """The series a claim is judged against: as it stands when the claim names no period or names its latest; up to
    the period it names when it names one other period the series has a move into; otherwise None, when the claim
    is about a span of periods, a period of another frequency or a period the series lacks."""
    if spans(text, s, mode):
        return None
    found, other = _named(text, s, date)
    if not found:
        return None if other else s
    if s.latest in found:
        return s
    if len(found) == 1:
        p = found.pop()
        if p in s.values and s.periods.index(p) >= 1:
            return _upto(s, p)
    return None


def _sign(v: float) -> int:
    return (v > 0) - (v < 0)


def _named_balance(text: str) -> str | None:
    """'deficit' or 'surplus' when the claim names one before its verb, as in 'the deficit increased'."""
    kind = BALANCE_KIND.search(text)
    verbs = [m.start() for m in (UP.search(text), DOWN.search(text), FLAT.search(text)) if m]
    return kind.group(1).lower() if kind and (not verbs or kind.start() < min(verbs)) else None


def _pace(claim_text: str, rate: bool) -> bool:
    """Whether a pace word ('slowed', 'picked up') speaks of the pace of growth. With its figure straight after it
    ('eased 2.0%') it states the change of the measure itself, unless the subject is the rate of growth ('GDP growth
    eased 0.3 per cent'): a rate's change would be in percentage points, so a figure in per cent is where the rate
    went, and is judged as the latest value."""
    return bool(FASTER.search(claim_text) or SLOWER.search(claim_text)) and (
        rate or not PACE_WITH_FIGURE.search(claim_text))


def _claim(claim_text: str, s: Series, mode: str, rate: bool = False) -> tuple[int | None, int | None]:
    """The direction the claim states and the direction the data show, each +1, -1, 0 or None."""
    claimed = claimed_direction(claim_text)
    move = story.direction(s, s.previous, s.latest) if s.previous else None
    if mode == "growth":
        faster, slower = bool(FASTER.search(claim_text)), bool(SLOWER.search(claim_text))
        if _pace(claim_text, rate):
            # 'slowed' and 'picked up' speak of the pace of growth: whether the rate itself went down or up.
            return (None if faster == slower else (1 if faster else -1)), move
        return claimed, _sign(s.rounded(s.last))
    if mode == "index":
        return claimed, _sign(s.rounded(s.last))
    if mode == "balance" and move is not None:
        named = _named_balance(claim_text)
        if named:
            # 'The deficit increased' speaks of the size of the deficit: the balance went down.
            return claimed, move * (1 if named == "surplus" else -1)
        if SIZE.search(claim_text):
            return claimed, move * (1 if s.last > 0 else -1)
    return claimed, move


def _test(claim_text: str, s: Series, mode: str, d: Data, band_only: bool = False,
          rate: bool = False) -> str | None:
    """'consistent', 'inconsistent' or None for a claim about a series as it stood. Every part of the claim the data
    can test must hold for it to be consistent. With band_only, only where inflation sits against the target band is
    tested, for a claim whose moves are over a span the data's one-period move does not cover."""
    if mode == "context":
        return None
    claim_text = STATE.sub(" ", COMPARED.sub(" ", claim_text))
    held: list[bool] = []
    where = band_claim(claim_text) if s.key.startswith("cpi_m_") else None
    actual_where = story.against_band(s.last, target_band(d)) if where else None
    if where and actual_where:
        held.append(where == actual_where)
    if band_only:
        return ("consistent" if all(held) else "inconsistent") if held else None
    if mode == "index" and re.search(rf"\b(?:to|at)\s+{_NUM}{_UNIT}(?![a-z])", claim_text, re.I):
        # 'fell to 3.8 per cent' and 'stands at 3.8 per cent' state the annual rate itself, so it is read as a level.
        mode = "level"
    if mode == "balance" and story.balance(s.last) != story.balance(0):
        # 'The deficit narrowed' is wrong of a balance in surplus, whatever the move.
        named = _named_balance(claim_text)
        if named:
            held.append(named == ("surplus" if s.last > 0 else "deficit"))
    claimed, actual = _claim(claim_text, s, mode, rate)
    allowed = _allowed(claim_text, s, mode, d, actual, rate)
    if (mode == "level" and actual == 0 and claimed in (1, -1) and s.previous
            and _sign(s.diff(s.previous, s.latest)) == claimed):
        # 4.67 to 4.74 shows as 4.7 both times: 'rose' is true of the unrounded figures and the shown ones say held,
        # so the claim is not judged either way, not even on its figure: 'fell to 66.5 per cent' marked as matching
        # beside 'held at 66.5%' would read as a contradiction.
        return None
    stated = figures(claim_text)
    if stated and mode != "balance":
        # A figure must be the latest value. One that isn't measures something else, such as a monthly change
        # beside an annual series, so the sentence's direction is not judged.
        if any(_near(s, v, dp, d) for v, dp in stated):
            held.append(claimed is None or not allowed or claimed in allowed)
    elif mode != "index" and claimed is not None and allowed:
        # An index's direction is judged only beside its latest figure: without one, the period it moved over is
        # not known.
        held.append(claimed in allowed)
    if not held:
        return None
    return "consistent" if all(held) else "inconsistent"


def _allowed(claim_text: str, s: Series, mode: str, d: Data, actual: int | None, rate: bool = False) -> set[int]:
    """The directions the data allow. For a change calculated from rounded index levels, read by its sign, that is
    every sign a change the unrounded levels allow could have: levels of 112.1 and 112.2 allow no change at all."""
    if actual is None:
        return set()
    bounds = level_bounds(s, d, s.latest) if mode == "growth" else None
    if bounds is None or _pace(claim_text, rate):
        return {actual}
    lo, hi, _ = bounds
    tiny = 1e-9  # the bounds are calculated in floating point; a bound of zero may come out a hair either side
    return {sign for sign, ok in ((1, hi > tiny), (-1, lo < -tiny), (0, lo <= tiny and hi >= -tiny)) if ok}


def level_bounds(s: Series, d: Data, p: str) -> tuple[float, float, int] | None:
    """For a change calculated from published index levels, the lowest and highest change the unrounded levels
    could give (each level within half a unit in its last published place), and the places the levels are
    published to. None when the series is not such a change or its levels are missing."""
    m = LEVELS_OF.fullmatch(s.key)
    levels = d.series.get(f"icp_{m.group(2)}") if m and s.source in ROUNDED_LEVELS else None
    if levels is None:
        return None
    before = shift(p, -LAGS[m.group(1)])
    if before not in levels.values or p not in levels.values:
        return None
    a, b, h = levels.values[before], levels.values[p], 0.5 * 10 ** -levels.decimals
    if a - h <= 0:
        return None
    return ((b - h) / (a + h) - 1) * 100, ((b + h) / (a - h) - 1) * 100, levels.decimals


def _near(s: Series, v: float, dp: int, d: Data) -> bool:
    """A stated figure is the latest value at the places it is written to. For a change calculated from rounded index
    levels, it may be any figure that, at the places it is written to, could round from a change the unrounded
    levels allow."""
    if round(abs(s.last), dp) == round(abs(v), dp):
        return True
    bounds = level_bounds(s, d, s.latest)
    if bounds is None:
        return False
    lo, hi, _ = bounds
    small, big = (0.0 if lo <= 0 <= hi else min(abs(lo), abs(hi))), max(abs(lo), abs(hi))
    half = 0.5 * 10 ** -dp
    return abs(v) - half <= big and abs(v) + half >= small


def as_calculated(s: Series, d: Data) -> Series:
    """The series with the changes calculated from the published index levels in place of the figures the RBA's
    release states, so that the release's own sentences are tested against the levels and not against themselves."""
    swapped = {p: d.calculated[(s.key, p)] for p in s.values if (s.key, p) in d.calculated}
    if not swapped:
        return s
    return dataclasses.replace(s, values={p: swapped.get(p, v) for p, v in s.values.items()})


def _prices_in_general(s: Series, text: str) -> bool:
    """Whether a sentence set beside the Index of Commodity Prices speaks of commodity prices without naming the index:
    'energy and most related commodity prices remain higher' is not about the index's latest month."""
    return bool(ICP_CHANGE.fullmatch(s.key)) and not re.search(
        r"\b(?:sub)?ind(?:ex|ices)\b|\b(?:SDR|Australian dollar|A\$) terms\b", text, re.I)


def check(q: Quote, d: Data, section: str | None = None) -> Verdict | None:
    """The data's verdict on one quoted sentence, or None when no series in the report covers it.

    A claim about the past is tested against the data as they stood when the document was published, and against
    the period it names when that is not the latest. When newer data have come out since, the verdict says what they
    show as well. A forecast is never marked right or wrong, and the part of a sentence before its forecast is
    tested on its own. A possibility, a comparison with a forecast and a claim over a span of periods are shown
    beside the data, not judged.
    """
    if section == "budget":
        return None
    found = _subject(q.text, d, section)
    if found is None:
        return None
    shown_series, mode, start, end = found
    # Judged on the changes calculated from the published levels; shown as the page shows them.
    s = as_calculated(shown_series, d)
    then, known = as_at(s, d, q.date)
    shown_then, _ = as_at(shown_series, d, q.date)
    # An ABS release can only be judged against data for the period it reports. When the release page and the Data
    # API are on different releases (a release hour, or one of them failed to update), the claim is shown, not judged.
    # Series shown for context only are never judged, so they carry no such note.
    other_period = bool(q.period and mode != "context" and freq(q.period) == freq(s.latest) and q.period != s.latest)
    # A release that reports the series' latest period, which the series' own release page dates later (the
    # Balance of Payments reports the terms of trade a day before the National Accounts): the data shown are the
    # period it reports, but whether they are what it reports cannot be confirmed.
    reported = bool(q.period and not other_period and q.period == s.latest and known == "then")
    if reported:
        then, shown_then = s, shown_series
    judged = known != "unknown" and not other_period and not reported
    cause = " The data show the change, not what caused it." if CAUSE.search(q.text) else ""
    band = target_band(d)

    def reading(x: Series) -> str:
        text = latest_text(x, mode)
        if x.key.startswith("cpi_m_") and band and band_claim(q.text):
            text += f", {story.against_band(x.last, band)} the {story.band_text(band)} target band"
        return text

    # Blanked rather than cut, so that places in the text still line up.
    forecast = FORECAST.search(AGAINST_FORECAST.sub(lambda m: " " * len(m.group(0)), q.text))
    said = predicate(q.text, end)
    if forecast and forecast.start() >= end:
        said = said[: max(0, forecast.start() - end)]
    claim = q.text[:end] + said
    possible = bool(HYPOTHETICAL.search(claim))
    # About the indicator itself, and asserted rather than denied.
    about = not (GOVERNED.search(q.text[:start]) or DENIED.search(_clause_before(q.text[:start]) + said)
                 or _prices_in_general(shown_series, q.text))
    judged = judged and about
    testable = (judged and said.strip() and not (forecast and forecast.start() < end)
                and not TREND.search(q.text))
    # Whether the claim makes a claim the data could test at all, before its period and its mood are read.
    rate = mode == "growth" and names_rate(q.text, end)
    claims = bool(testable and _test(said, then, mode, d, rate=rate))
    testable = testable and not possible
    target = judged_on(claim, then, q.date, mode) if testable else then
    result = _test(said, target, mode, d, rate=rate) if testable and target is not None else None
    if testable and target is None and not _named(claim, then, q.date)[0] and spans(claim, then, mode):
        # 'Since the previous meeting, ... inflation remains elevated': where inflation sits now is still tested.
        result = _test(said, then, mode, d, band_only=True, rate=rate)
    # A figure stated anywhere before a forecast still counts, such as 'leave the cash rate target unchanged at 4.85'.
    if (result is None and judged and not forecast and not TREND.search(q.text) and figures(q.text[end:])
            and not HYPOTHETICAL.search(q.text)):
        target = judged_on(q.text, then, q.date, mode)
        result = _test(q.text[end:], target, mode, d, rate=rate) if target is not None else None
    if result == "inconsistent" and known == "then" and any(_near(target, v, dp, d) for v, dp in figures(said)):
        # The stated figure still holds, so only the move differs. The earlier value may have been revised since the
        # document was published, and the data read here hold only the latest version of it.
        result = None
    earlier = target.latest if target is not None and target.latest != then.latest else None

    parts = [story.sentence(reading(_upto(shown_then, earlier) if earlier else shown_then))]
    if known == "then" and not reported or earlier:
        parts.append(story.sentence(f"since then, {reading(shown_series)}"))
    if other_period:
        parts.append(f"The release quoted reports {story.period(q.period)}, and the data read here run to "
                     f"{story.period(s.latest)}, so the sentence is not judged against them.")
    elif reported:
        parts.append("These data are dated by a release published after the one quoted, so whether they are the "
                     "figures it reports could not be confirmed, and the sentence is not judged against them.")
    elif known == "unknown":
        parts.append("Which of these data had been published when this was said could not be confirmed, so the "
                     "sentence is not judged against them.")
    elif possible and claims and not forecast:
        parts.append("The sentence speaks of what may happen, so it is not judged against the data.")
    elif target is None and claims and not forecast and result is None:
        parts.append("The sentence speaks of another period, or of a span of periods, than the move shown here, so "
                     "it is not judged against these data.")
    if forecast:
        parts.append("The forecast in this sentence can be tested when the period it covers is published.")
    parts += _rounding_note(result, q.text[end:], target if target is not None else then, d)
    text = " ".join(parts) + cause
    if result:
        return Verdict(result, text, s.key)
    return Verdict("forecast" if forecast else "context", text, s.key)


def _rounding_note(result: str | None, text: str, s: Series, d: Data) -> list[str]:
    """When a release's figure matches only within the rounding of the published index levels, what the levels give
    and how far that is from the release's figure."""
    stated = figures(text)
    bounds = level_bounds(s, d, s.latest)
    if result != "consistent" or not stated or bounds is None:
        return []
    if any(round(abs(s.last), dp) == round(abs(v), dp) for v, dp in stated):
        return []
    v, dp = min(stated, key=lambda x: abs(abs(x[0]) - abs(s.last)))
    calc = round(abs(s.last), dp)
    gap = round(abs(calc - abs(v)), dp)
    places = bounds[2]
    return [f"The change calculated from the index levels in the {d.publisher(s.source)}'s "
            f"{d.title(s.source).split(':')[0]}, which are published to {story.count_word(places)} decimal "
            f"place{'' if places == 1 else 's'}, is {story.pct(calc, dp)}, {story.num(gap, dp)} percentage "
            f"point{'' if gap == 1 else 's'} from the release's figure."]
