"""Sets the latest data beside an official sentence.

For each quoted sentence this finds the indicator it is about, reads what the sentence states about it (a direction, a
figure, a place against the inflation target, or a forecast) and checks that against the data. The rules are
deliberately narrow, and lean one way: telling readers that a true official sentence is wrong is the worst mistake this
page can make. So a claim is called wrong only when the data plainly settle it, a claim they can't settle is shown
beside them without a verdict, and a sentence about something the data don't measure gets no data line at all.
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
# trimmed mean fell to 3.8 per cent"). Labour costs are not here: they also turn on productivity, which the Wage Price
# Index does not measure.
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

# What each series is called in a data line. A series not named here goes by its publisher's name.
NAMES = {"cpi_m_10001": "inflation", "cpi_q_999901": "inflation", "cpi_m_999902": "underlying inflation",
         "cpi_q_999902": "underlying inflation", "cpi_m_999903": "weighted median inflation",
         "cpi_q_999903": "weighted median inflation", "wpi": "wages", "real_wpi": "real wages", "gdp_q": "the economy",
         "gdp_y": "the economy", "business_investment_q": "business investment",
         "business_investment_y": "business investment", "cash_rate": "the cash rate target",
         "new_loans_q": "the value of new home loans",
         "new_loans_owner_occupier_q": "the value of new owner-occupier home loans",
         "new_loans_investor_q": "the value of new investor home loans"}
BALANCE_NAMES = {"goods_balance": "the goods trade", "current_account": "the current account"}

# The same measure over the year, for a clause that speaks of growth over the year, and the same measure by quarter,
# for a forecast that names a quarter.
ANNUAL_SERIES = {"gdp_q": "gdp_y", "business_investment_q": "business_investment_y"}
QUARTERLY_SERIES = {"cpi_m_10001": "cpi_q_999901", "cpi_m_999902": "cpi_q_999902", "cpi_m_999903": "cpi_q_999903"}

# Australian states, territories and capitals: a figure for one is not the national figure.
_STATES = (r"new south wales|nsw|victoria|queensland|south australia|western australia|tasmania|northern territory|"
           r"act|australian capital territory|sydney|melbourne|brisbane|perth|adelaide|hobart|darwin|canberra")
_ECONOMIES = (r"us|u\.s\.|american|uk|u\.k\.|british|canadian|chinese|european|euro area|japanese|indian|german|"
              r"new zealand|overseas|foreign")

# Words that, next to an indicator's name, make it another measure or another economy: 'youth unemployment rate',
# 'services inflation', 'unit labour costs', 'inflation expectations', 'GDP per capita', 'growth in our major
# trading partners'. A name that is the object of a share, a level or a contribution ('33.2 per cent of GDP',
# 'payments-to-GDP', 'the level of GDP', 'contributing 0.8ppt to GDP growth') is not what the sentence is about
# either. A name so qualified is not taken as the subject.
QUALIFIED_BEFORE = re.compile(
    rf"\b((?:{_STATES}|{_ECONOMIES})(?:'s)?|"
    r"youth|male|female|regional|unit|services|goods|rents?|rental|housing|house|dwelling|food|imported|global|world|"
    r"wage|cyclical|structural|private|public|"
    r"sector|core|electricity|energy|fuel|insurance|(?:non-)?tradables?|market|(?:non-)?mining|first home buyers?|"
    r"(?:import|export|producer) prices?|"
    r"nominal|in nominal terms,?|monthly|per cent of|percentage points? of|share of|percentage of|level of|"
    r"long[- ]run|potential|non-accelerating|relative to|debt to|than|"
    r"(?:contribut|detract|subtract)\w*(?:\s+\S+){0,4}?\s+(?:to|from))(?:\s+prices?)?(?:\s+real)?\s+$"
    r"|(\w[-\u2013]to[-\u2013])$")
# After the name, with 'growth' or 'rates' between ('GDP growth in the United States', 'inflation rates in many
# advanced economies').
QUALIFIED_AFTER = re.compile(
    r"^\s*(?:(?:growth|rates?)\s+)?(expectations|pressures|outlook|targets?|forecasts?\b(?! to\b)|assumptions|"
    r"indexation|per (?:capita|person|hour)|abroad|and services|"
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
# Another economy named anywhere in a sentence that does not name Australia: 'Inflation has been above target ... given
# the United Kingdom is a net importer of energy'.
FOREIGN = re.compile(r"\b(?:the united (?:states|kingdom)|china|japan|euro area|federal reserve|european central bank|"
                     r"new zealand|india|korea)\b")
HOME = re.compile(r"\b(?:australian?|rba|domestic(?:ally)?)\b")
# Qualifiers that name the measure the series already is (the loan commitments series are for housing, and business
# investment is the ABS's 'Total private business investment'), and qualifiers that make another measure of only
# some series: hours worked are monthly only in the Labour Force survey, which the hours series here is not; GDP here
# is in chain volumes, so nominal GDP is another measure, while the Wage Price Index measures nominal wages.
QUALIFIER_FITS = {"new_loans_q": {"housing", "excluding"}, "new_loans_owner_occupier_q": {"housing", "excluding"},
                  "new_loans_investor_q": {"housing", "excluding"}, "business_investment_q": {"private"}}
QUALIFIER_ONLY = {"target": {"cpi_m_10001"}, "targets": {"cpi_m_10001"}, "monthly": {"hours_q"},
                  "and services": {"goods_balance"},
                  "nominal": {"gdp_q"}, "in nominal terms": {"gdp_q"}, "in nominal terms,": {"gdp_q"}}


# A sentence on another basis than the series, or that leaves something out of the measure. 'Trend' counts only as a
# basis ('trend terms', 'the trend unemployment rate'), not in 'below trend' or 'the downward trend'.
TREND = re.compile(r"\btrend (?:terms|estimates?|basis|series)\b")
TREND_NAME = re.compile(r"(?<!below )(?<!above )\btrend\s+$")
ORIGINAL = re.compile(r"\boriginal (?:terms|basis|series|estimates?)\b|\bin original\b")
ADJUSTED = re.compile(r"\bseasonally adjusted\b")
# The CPI's change over a month or a quarter: the series here are over the year.
SHORT_INFLATION = re.compile(r"\b(?:monthly|quarterly)\s+(?:(?:headline|underlying|trimmed mean|cpi)\s+)*inflation\b")
LEAVES_OUT = re.compile(r"\b(?:abstracting from|apart from|except(?: for)?|exception of|other than|net of)\b")
EXCLUDING = re.compile(r"\bexcluding\b")
# A group of people or of goods after the name, in its own clause: 'to 4.5% for males', 'inflation in electricity'.
GROUP = re.compile(r"(?:\b(?:for|among)|^\s*(?:of|in))\s+(?:the\s+)?(?:males?|females?|men|women|"
                   r"young(?:er)? (?:people|workers)|youth|"
                   r"first home buyers?|food|electricity|energy|fuel|automotive fuel|housing|rents?|health|education|"
                   r"clothing|transport|insurance|alcohol|tobacco|recreation|furnishings|communication|travel)\b")

# A noun that governs the indicator's name and is what the sentence is really about: 'risks to inflation have eased',
# 'the rise in the unemployment rate has slowed'. 'Growth in' is not one: it names the rate itself.
GOVERNED = re.compile(
    r"\b(?:risks?|uncertaint(?:y|ies)|concerns?|progress|outlook|effects?|impacts?|pressures?|increases?|rises?|"
    r"declines?|falls?|decreases?|reductions?|slowdown|slowing|easing|pick-?up|components?|persistence|forecasts?|"
    r"pace|share|period)\s+(?:to|about|on|in|for|of|from|with|off)\s+"
    r"(?:(?:the|both|headline|annual|high|elevated)\s+)*$", re.I)
# What someone means to do about the indicator is not what it did: 'to help bring inflation back to target'.
INTENT = re.compile(r"\b(?:to|will|helps?|helping|and|in|of|ensur\w+)\s+(?:\w+\s+){0,2}?(?:bring|return|returning|"
                    r"reduce|reducing|"
                    r"keep|keeping|get|push|support|address|control)\s+(?:\w+\s+)?$", re.I)



# Where a clause ends. The comma in '$1,237m' ends nothing.
CLAUSE_END = re.compile(r",(?!\d)|;|\.\s|\b(?:and|but|while|whilst|which|whereas|although|though)\b")


def _clause_before(before: str) -> str:
    """The words of the name's own clause that come before it."""
    cuts = list(CLAUSE_END.finditer(before))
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
        if word is None:  # a ratio, such as 'payments-to-GDP'
            return True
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
# with 'over the past year' or 'in Australian dollar terms' is read on its annual or Australian dollar series. Single
# commodities have no series here: the ABS's monthly export groups are values, not prices.
COMMODITY_SUBJECTS: list[tuple[str, str, str]] = [
    (r"spot prices", "icp_m_AIS_SDR", "growth"),
    (r"australian dollar terms|a\$ terms", "icp_m_AI_AD", "growth"),
    (r"\bthe index\b|commodity prices", "icp_m_AI_SDR", "growth"),
    (r"non-rural", "icp_m_NR_SDR", "growth"),
    (r"(?<!non-)\brural\b", "icp_m_RC_SDR", "growth"),
    (r"base metals", "icp_m_BM_SDR", "growth"),
    (r"bulk commodities", "icp_m_BC_SDR", "growth"),
]
# Several subindices in one claim, of which a data line could show only one.
SUBINDICES = re.compile(r"\bsubindices\b", re.I)
ICP_CHANGE = re.compile(r"icp_([my])_(.+)_(SDR|AD)")
OVER_YEAR = re.compile(r"\bannual(?:ly)?\b|\byear-ended\b|\bthrough[- ]the[- ]year\b|\btwelve[- ]months?\b|"
                       r"\b12[- ]months?\b|"
                       r"\b(?:over|in|through) the (?:past |last )?year\b|\bsince \w+ (?:19|20)\d{2}\b", re.I)
OVER_QUARTER = re.compile(r"\b(?:in|over|during|this|of) (?:the )?(?:\w+ )?(?:month|quarter)\b|\bquarterly\b|"
                          r"\bmonthly\b", re.I)
AUD_TERMS = re.compile(r"\baustralian dollar terms\b|\ba\$ terms\b", re.I)
SDR_TERMS = re.compile(r"\bsdr terms\b", re.I)
# A year the series here do not measure: a financial year ('2026\u201327'), or an average over a year or other time.
OTHER_YEAR = re.compile(r"\b(?:19|20)\d{2}\s?[\u2013-]\s?\d{2}\b|\bfinancial year\b|\byear[- ]average\b|\baverag(?:ed|"
                        r"ing)\b|\bon average\b",
                        re.I)

# 'As expected, GDP grew' reports an outcome, and 'higher than forecast' compares with one; neither is a forecast. Nor
# is 'the outlook is uncertain'.
FORECAST = re.compile(r"(?<!than )(?<!previously )(?<!as )(?<!than-)\b(expects?|expected|forecasts?|projections?|"
                      r"projected|will|"
                      r"is set to|are set to|anticipated|likely to|by the end of|next year|in coming)\b", re.I)
# What a forecast can say of an indicator: where it goes or stays.
FORECAST_SAYS = re.compile(r"\b(?:return|persist|peak|remain|reach|eas(?:e|ing)|moderat\w+|slow\w*|pick(?:ing)? up|"
                           r"increase|"
                           r"decrease|rise|rising|fall|decline|grow|stay|stabilise|converge|lower|higher|target)\b|"
                           r"\d", re.I)
# A forecast of what the indicator does to something else: 'higher inflation is expected to weigh on incomes'.
FORECAST_OF_OTHER = re.compile(r"\b(?:to|will)\s+(?:(?:continue to|best|help)\s+)?(?:weigh|support|dampen|affect|"
                               r"constrain|reduce|boost|add|"
                               r"contribute|lead|put|drag|limit|influence|ensure|depend|respond)\b", re.I)
# What the Board or the Government 'will' do is a statement of intent, not a forecast.
INTENTION = re.compile(r"\b(?:board|bank|rba|government|treasury|committee)\b(?:(?!\bthat\b)[^.;,])*?\bwill\b", re.I)
# An outcome set against a forecast ('in line with the May forecasts', 'lower than had been expected'). These words are
# not themselves a forecast.
AGAINST_FORECAST = re.compile(
    r"\b(?:than|in line with|consistent with|above|below|relative to|compared (?:with|to))\s+"
    r"(?:(?!(?:is|are|be|will)\b)[\w'\u2019-]+\s+){0,5}?(?:forecasts?|projections?)\b"
    r"|\bthan\s+(?:(?:was|were|had|been|previously)\s+)+(?:expected|anticipated|forecast|projected)\b", re.I)
SIZE = re.compile(r"\b(widened|narrowed|larger|smaller)\b", re.I)
UP = re.compile(r"\b(rose|risen|rise|rising|increased|increase|increasing|higher|grew|grown|growing|growth in|up|"
                r"strengthened|"
                r"accelerated|picked up|widened|climbed|gained|lifted|raised)\b", re.I)
# 'Fell short of forecasts' is not a fall.
DOWN = re.compile(r"\b(fell(?! (?:short|behind|within))|fallen|fall|falling|declined|declining|decline|decreased|"
                  r"decrease|decreasing|lower|eased|ease|easing|"
                  r"weakened|softening|softened|slowed|slowing|contracted|narrowed|moderated|moderating|"
                  r"moderate(?=[.,;]?$)|"
                  r"dropped|lowered|cut|reduced|down)\b", re.I)
# 'Remained' and 'held' say there was no change only when a figure or a word such as 'steady' follows, or nothing:
# 'remained at 4.3 per cent', but not 'remained low'.
FLAT = re.compile(r"\b(?:unchanged|steady|stable|little changed|(?:remained|(?<!been )held)(?=\s*(?:$|[.,;(]|(?:in|"
                  r"over|during)\b|"
                  r"(?:(?:at|around|near|about|close to)\s+)+\d)))", re.I)
# 'Broadly stable' and 'little changed' allow a small move, so a small move does not make them wrong.
ROUGHLY = re.compile(r"\b(?:broadly|largely|little|roughly|relatively|fairly|reasonably|generally|around|"
                     r"about)\b", re.I)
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
_COMPARATIVE = r"\b(?:higher|lower|stronger|weaker|faster|slower|more|less|larger|smaller)\b"
COMPARED = re.compile(_COMPARATIVE + r"[^.,;]*?\bthan\b"
                      r"[^.,;]*?\b(?:expected|forecasts?|projections?|anticipated|projected|previously|(?:a|one|two|"
                      r"three|four|five|six|\d+) "
                      r"(?:weeks?|months?|quarters?|years?) (?:earlier|ago)|(?:it|they) (?:was|were)|prior to|"
                      r"before)\b", re.I)
# Any other comparison ('growing faster than any major advanced economy', '\u00bd of a per cent lower ... compared to the
# forecasts') sets the indicator against something the data here do not hold. 'Compared with 4.3 per cent in September'
# is not one, and nor is 'less than 2 per cent'.
SET_AGAINST = re.compile(_COMPARATIVE + r"[^.;]*?\bthan\b(?!\s+[\d\u00bc\u00bd\u00be])|\bcompared (?:to|"
                                        r"with)\b(?!\s+(?:a \w+ of\s+)?\$?\d)|"
                         r"\brelative to\b", re.I)
# A rise, fall or increase named as a thing is not a move of the indicator: 'an increase in building construction', 'a
# real wage increase'.
NOUN_MOVE = re.compile(r"\b(?:an?|the|this|that|any|some|further|no)\s+(?:\w+\s+)?(?:increase|rise|fall|decline|"
                       r"decrease|"
                       r"reduction|cut|pick-up)\b", re.I)
NAMED_MOVE = re.compile(r"^\s*(?:increase|rise|fall|decline|decrease|cut)\b", re.I)
# A possibility is not a claim about the data. 'may' is the verb only in lower case; 'May' is the month.
HYPOTHETICAL = re.compile(r"(?i:\b(?:scenarios?|could|might|if|would|should|whether|needs? to)\b)|\bmay\b")
# A move over a time the sentence does not state: 'has risen', 'is easing', 'continues to moderate', 'gradually'. The
# latest month going the other way does not make it wrong.
UNSTATED_SPAN = re.compile(
    r"\b(?:has|have|had)\s+(?:\w+\s+){0,3}?(?:risen|fallen|\w+ed|grown|rising|falling|\w+ing|come|gone|cut)\b|"
    r"\b(?:is|are|was|were|been|appears? to be)\s+(?:\w+\s+)?(?:rising|falling|increasing|decreasing|declining|easing|"
    r"slowing|"
    r"growing|moderating|softening|accelerating|picking)\b|\bcontinu(?:es|ed|ing) to\b|"
    r"\b(?:gradually|steadily|recently|lately|over time|trend(?:ing|ed))\b", re.I)
# A claim over a span of periods ('several times this year', 'since June', 'in recent months') is not about the latest
# one-period move.
SPAN = re.compile(r"\b(?:this year|so far|twice|(?:several|many|two|three|four|five|a number of) times|since|"
                  r"(?:in|over|during) recent (?:weeks|months|quarters|years)|"
                  r"(?:in|over|during) (?:the )?(?:past|last|recent) (?:[\w-]+ ){1,3}(?:weeks|months|quarters|years)|"
                  r"between (?:january|february|march|april|may|june|july|august|september|october|november|december)|"
                  r"(?!(?:12|twelve)\b)[\w-]+ (?:months|quarters|years) (?:to|ending)|consecutive|earlier (?:this|in)|"
                  r"(?:weeks?|months?|quarters?) ago|prior to|from (?:its|their|the) (?:[\w-]+ )?(?:peak|trough|"
                  r"high|low)|(?:first|second) half of|"
                  r"(?:in|over|during|through|throughout|late|early|start of|end of) (?:19|20)\d{2}(?!-))\b", re.I)
# A move over a year. It is the latest move of a rate that is itself over the year, but not of a level or of a
# quarterly rate, whose latest move is over one month or quarter.
YEAR_SPAN = re.compile(r"\bover the (?:past |last )?(?:year|12 months|twelve months)\b|"
                       r"\bin the (?:past |last )?(?:year|12 months|twelve months)\b", re.I)
# 'over the past year' speaks of the time before now, even of a rate that is itself over the year.
PAST_YEAR = re.compile(r"\bthe (?:past|last) (?:year|12 months|twelve months)\b", re.I)
# A month or quarter named only as where a move started: 'has increased from 4.1 per cent in January'.
STARTS = re.compile(r"\bfrom\b(?:(?!\bto\b)(?:[^,;.]|\.\d))*?\b(?:January|February|March|April|May|June|July|August|"
                    r"September|"
                    r"October|November|December)(?:\s+quarter)?(?:\s+(?:19|20)\d{2})?\b")
# The same time a year before: 'higher than a year earlier', 'up from 4.3 per cent a year ago'.
YEAR_BEFORE = re.compile(r"\b(?:a|one) year (?:earlier|ago)\b", re.I)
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


# Every figure a clause can give an indicator: a per cent, or a change in points. 'from 4.3 to 4.9 per cent' gives two.
STATED = re.compile(r"(?P<n>-?\d+(?:\.\d+)?)\s*(?P<frac>[\u00bc\u00bd\u00be])?\s*(?:(?P<pct>%|per\s*cent\b)|"
                    r"(?P<pp>percentage points?|ppts?\b|pts\b|pp\b)|(?P<bp>basis points?))|"
                    r"(?<=from )(?P<first>\d+(?:\.\d+)?)(?= to \d)", re.I)
# Dollar figures, as '$1,237m', '$4.9b' or '$37.7 billion'.
DOLLARS = re.compile(r"\$\s?(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>m|b|bn|million|billion)\b", re.I)
# Words just before a figure that make it an earlier one ('up from 4.3', 'after decreasing by 3.5') or a bound ('less
# than 2', 'above 3').
EARLIER = re.compile(r"\b(?:from|after|compared (?:with|to)|than|following)\b[^\d,;]*$", re.I)
BOUND = re.compile(r"\b(?:(above|over|more than|at least)|(below|under|less than|at most))\s+$", re.I)
# A share of something ('13.9 per cent of nominal GDP') is not the indicator's own rate.
SHARE = re.compile(r"\s+of\s+(?!the (?:year|month|quarter))")
# A clause that goes on about the same indicator without naming it again: ', up from 4.3 per cent', 'and 3.5% over the
# year', 'but remains above target'.
GOES_ON = re.compile(r"^(?:[,;]|and|but|which|while|though|although|\s)*(?:(?:by|to|at|its|is|was|were|are|has|have|"
                     r"had|been|remains?|"
                     r"remained|up|down|rose|fell|grew|increased|decreased|declined|eased|slowed|from|after|"
                     r"compared (?:with|to)|"
                     r"still|also|then|now|around|about|a further|within|above|below)\b|\$?\d)", re.I)
# 'Its lowest in a decade' and 'for the third consecutive quarter' are not tested here, so they can't be said to match.
RECORD = re.compile(r"\b(?:(?:high|low|fast|slow|strong|weak|large|small)est|record|consecutive)\b", re.I)
# How an indicator stands, in words the data can be set beside but not test: 'remains low', 'has been strong'.
STANDS = re.compile(r"\b(?:is|are|was|were|be|been|remains?|remained)\s+(?:\w+\s+){0,3}?(?:high|low|strong|weak|"
                    r"subdued|solid|"
                    r"robust|resilient|moderate|modest|elevated|higher|lower|stronger|weaker)\b", re.I)
# The Board's decision on the cash rate, whose verb comes before the name: 'decided to lower the cash rate target'.
DECISION = re.compile(r"\b(?:(?P<voted>voted)\s+to|(?:decided|agreed|appropriate)\s+to|has|have|had|board)?\s*\b"
                      r"(?:(?P<up>increased?|raised?|lift(?:ed)?)|(?P<down>lower(?:ed)?|reduced?|cut)|"
                      r"(?P<flat>leave|left|keep|kept|hold|held|maintain(?:ed)?))\s+(?:the\s+)?$", re.I)
# A claim about headline and underlying inflation together.
BOTH = re.compile(r"\b(?:both )?headline and (?:underlying|trimmed mean) inflation\b", re.I)
# Words set between commas inside a claim, which do not end it.
ASIDE = re.compile(r",\s*(?:in )?seasonally adjusted(?: terms)?,|,\s*as (?:measured|represented) by[^,.;]*,", re.I)
# The ABS gives the number of new loans before their value; only the value has a series here.
NUMBER_OF_LOANS = re.compile(r"\bnumber of\b.*$", re.I)
VALUE_CLAUSE = re.compile(r"\bthe value\b", re.I)


@dataclass(frozen=True)
class Verdict:
    kind: str  # "consistent", "inconsistent", "forecast" or "context"
    text: str
    series: str | None = None

    @property
    def label(self) -> str:
        return {"consistent": "Matches the data", "inconsistent": "The latest data differ",
                "forecast": "Forecast", "context": "For context"}[self.kind]


# ------------------------------------------------------------------ what the sentence is about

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
            k = _span_key(key, low, m.start(), m.end(), d)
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
    clause = low[:start] + predicate(low, end)
    span = "y" if OVER_YEAR.search(clause) else icp.group(1)
    cur = "AD" if AUD_TERMS.search(clause) else ("SDR" if SDR_TERMS.search(clause) else icp.group(3))
    return f"icp_{span}_{icp.group(2)}_{cur}"


def _span_key(key: str, low: str, start: int, end: int, d: Data) -> str:
    """The series that covers the span the name's clause speaks of: 'annual GDP growth' and 'GDP grew 1.9 per cent over
    the year' are the annual series, 'GDP rose 0.3 per cent in the quarter' the quarterly one."""
    if ICP_CHANGE.fullmatch(key):
        return _commodity_key(key, low, start, end)
    annual = ANNUAL_SERIES.get(key)
    if annual not in d.series:
        return key
    said = predicate(low, end)
    figs = list(STATED.finditer(said))
    if len(figs) > 1:  # each figure has its own span, and the first decides the series
        said = said[: figs[1].start()]
    opening = low[:start] if low[:start].count(",") == 1 and low[:start].strip().endswith(
        ",") else _clause_before(low[:start])
    # A forecast of growth is of growth over a year, so it is set beside that.
    ahead = FORECAST.search(AGAINST_FORECAST.sub(" ", _clause_before(low[:start]) + " " + said))
    return annual if OVER_YEAR.search(opening + " " + said) or ahead else key


def different_measure(text: str, s: Series, start: int, end: int) -> bool:
    """Whether the sentence is on a basis the series does not have, leaves something out of the measure, or is about a
    group or another economy, so that the series does not measure what it states."""
    low = text.lower().replace("\u2019", "'")
    original = "original" in s.basis
    if TREND.search(low) or TREND_NAME.search(low[:start]) or LEAVES_OUT.search(low):
        return True
    if s.key.startswith("cpi_m_") and SHORT_INFLATION.search(low):
        return True
    if (ADJUSTED if original else ORIGINAL).search(low):
        return True
    if EXCLUDING.search(low) and "excluding" not in QUALIFIER_FITS.get(s.key, set()):
        return True
    if FOREIGN.search(low) and not HOME.search(low):
        return True
    return bool(GROUP.search(predicate(low, end)) or SUBINDICES.search(low))


def predicate(text: str, start: int) -> str:
    """What the sentence says about its subject: the words after the subject's name, up to the end of the clause."""
    rest = text[start:]
    cut = CLAUSE_END.search(rest)
    return rest[: cut.start()] if cut else rest


def _goes_on(text: str, start: int) -> list[str]:
    """The clauses straight after start that go on about the same indicator without naming it again."""
    out = []
    while start < len(text):
        lead = re.match(r"(?:[,;.\s]|and\b|but\b|while\b|which\b|though\b|although\b)*", text[start:]).end()
        clause = text[start: start + lead] + predicate(text, start + lead)
        if not GOES_ON.match(clause.strip()):
            break
        out.append(clause)
        start += len(clause)
    return out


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


# ------------------------------------------------------------------ the data line

def _name(s: Series) -> str:
    """The series' name in a sentence: a plain one, or its publisher's."""
    icp = ICP_CHANGE.fullmatch(s.key)
    if icp:
        terms = {"SDR": "SDR", "AD": "Australian dollar"}[icp.group(3)]
        return f"{story.mid(s.name.rsplit(', ', 1)[0])} in {terms} terms"
    return NAMES.get(s.key) or story.mid(s.name)


def _grows(s: Series, mode: str) -> bool:
    """Whether the data line reads the series as growth ('wages rose 3.5% over the year')."""
    return mode == "growth" or s.key == "wpi"


def _moved_words(s: Series, v: float, p: str) -> str:
    """'rose 0.3% in the September quarter 2026', judged at the places the value is shown to."""
    v = s.rounded(v)
    when = f"{'over the year to' if s.basis.startswith('year-ended') else 'in'} {story.period(p)}"
    up = "grew" if s.key.startswith("gdp") else "rose"
    return f"{up if v > 0 else 'fell'} {story.pct(abs(v), s.decimals)} {when}" if v else f"was unchanged {when}"


def latest_text(s: Series, mode: str, before: bool = False, exact: bool = False, where: str = "",
                stands: bool = False) -> str:
    """The latest value, and for a level the one before it. before adds the one before to growth as well; exact gives
    dollars in millions; where is the value's place against the target band; stands gives the level alone."""
    if mode == "balance":
        return _balance_text(s, exact)
    p, name, value = s.latest, _name(s), story.value(s, s.last)
    if _grows(s, mode):
        text = f"{name} {_moved_words(s, s.last, p)}"
        if s.previous and (before or mode != "growth"):
            v = s.rounded(s.values[s.previous])
            was = f"a fall of {story.pct(abs(v), s.decimals)}" if v < 0 else story.pct(v, s.decimals)
            text += f", after {was} in the previous {'quarter' if '-Q' in p else 'month'}"
        return text
    earlier = s.previous and not stands
    move = story.direction(s, s.previous, p) if earlier else 0
    word = {1: "rose to", -1: "fell to", 0: "was unchanged at" if earlier else "was"}[move]
    text = f"{name} {word} {value} in {story.period(p)}{where}"
    if move:
        text += f", from {story.value(s, s.values[s.previous])} in {story.pair(s.previous, p)[0]}"
    # A note on the latest period, such as a month not yet over or a level taken from the table of decisions.
    return f"{text} ({s.notes[p]})" if p in s.notes else text


def _balance_text(s: Series, exact: bool) -> str:
    """'The current account deficit rose to $37.7 billion in the September quarter 2026, from $32.8 billion in the June
    quarter'. In millions when billions would hide the move, or when exact."""
    now, p = s.last, s.latest
    name = BALANCE_NAMES.get(s.key, story.mid(s.name))
    if not s.previous or story.balance(now) == "balanced" or story.balance(s.values[s.previous]) == "balanced":
        return f"{story.mid(s.name)} was {story.balance(now)} in {story.period(p)}"
    was, when = s.values[s.previous], story.pair(s.previous, p)[0]
    if (now > 0) != (was > 0):
        return (f"{story.mid(s.name)} was {story.balance(now)} in {story.period(p)}, from {story.balance(was)} in "
                f"{when}")
    size = abs(now) - abs(was)
    exact = exact or bool(size) and story.money(now) == story.money(was)
    amount = (lambda v: f"${abs(v):,.0f} million") if exact else story.money
    name = f"{name} {'surplus' if now > 0 else 'deficit'}"
    if not size:
        return f"{name} was unchanged at {amount(now)} in {story.period(p)}"
    return f"{name} {'rose' if size > 0 else 'fell'} to {amount(now)} "\
               f"in {story.period(p)}, from {amount(was)} in {when}"


def _latest_figure(s: Series, mode: str) -> str:
    """The newest value, after a line about an earlier period."""
    value = story.balance(s.last) if mode == "balance" else story.value(s, s.last)
    return f"The latest figure is {value}, for {story.period(s.latest)}."


# ------------------------------------------------------------------ the claim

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
    if SPAN.search(text) or (freq(s.latest) == "M" and re.search(r"\b(?:in|over|during|"
                                                                 r"this) (?:the )?quarter\b", text, re.I)):
        return True
    if mode != "index" and not s.basis.startswith("year-ended"):  # an index is always read on its year-ended growth
        return bool(YEAR_SPAN.search(text))
    # An annual rate read as a level moves from one month or quarter to the next: 'inflation has eased over the past
    # year' is about more than that, while 'inflation was 4.9 per cent over the year to October' only names the rate.
    # Growth that 'picked up over the year' is about more than the latest quarter in the same way.
    pace = mode == "growth" and bool((FASTER.search(text) or SLOWER.search(text)) and YEAR_SPAN.search(text))
    return pace or mode == "level" and bool(PAST_YEAR.search(text))


def judged_on(text: str, s: Series, date: str | None = None, mode: str = "level") -> Series | None:
    """The series a claim is judged against: as it stands when the claim names no period, or up to the latest period it
    names; otherwise None, when the claim is about a span of periods, a period of another frequency or a period the
    series lacks."""
    if spans(text, s, mode):
        return None
    found, other = _named(STARTS.sub(" ", text), s, date)
    if not found:
        return None if other else s
    p = max(found)
    return _upto(s, p) if found <= set(s.values) and s.periods.index(p) >= 1 else None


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


def _claim(claim_text: str, s: Series, mode: str, rate: bool, base: str | None) -> tuple[int | None, int | None]:
    """The direction the claim states and the direction the data show from the base period, each +1, -1, 0 or None."""
    claimed = claimed_direction(claim_text)
    move = story.direction(s, base, s.latest) if base else None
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


def _shows(v: float, stated: float, places: int) -> bool:
    return round(abs(v), places) == round(abs(stated), places)


def _change_fits(s: Series, a: str, b: str, stated: float, places: int) -> bool:
    """Whether a stated change is the change from a to b: between the values as shown or unrounded, or, for a series
    compared in per cent, any change that values rounding to those shown could give."""
    x, y = s.values[a], s.values[b]
    if s.change == "pct":
        h, half = 0.5 * 10 ** -s.decimals, 0.5 * 10 ** -places
        changes = [abs(((y + i) / (x + j) - 1) * 100) for i in (h, -h) for j in (h, -h)]
        return min(changes) - half <= abs(stated) <= max(changes) + half
    return _shows(y - x, stated, places) or _shows(s.rounded(y) - s.rounded(x), stated, places)


def _figure_holds(m: re.Match, clause: str, nxt: int, s: Series, mode: str, d: Data, date: str | None,
                  base: str | None) -> bool | None:
    """Whether one figure of a clause is what the data give for it: the latest value, the value before or in the period
    it names, or the change between them. None when the series does not measure it (another span, or a share)."""
    before, after = clause[: m.start()], clause[m.end(): nxt]
    dollars = "unit" in m.groupdict()
    if dollars != (mode == "balance") or SHARE.match(after):
        return None
    if dollars:
        text = m.group("n").replace(",", "")
        scale = 1000 if m.group("unit").lower().startswith("b") else 1
        stated, places = float(text) * scale, len(text.partition(".")[2]) - (3 if scale == 1000 else 0)
    else:
        text = m.group("n") or m.group("first")
        stated, places = float(text), len(text.partition(".")[2])
        if m.group("frac"):
            stated, places = stated + FRACTION[m.group("frac")], 2
        if m.group("bp"):
            stated, places = stated / 100, 2
    named = {p for p in _named(after, s, date)[0] if p in s.values}
    # 'from 4.3 to 4.9 per cent' and 'after decreasing by 3.5 per cent in November' give the period before.
    if m.groupdict().get("first") or EARLIER.search(before):
        ago = s.year_ago() if YEAR_BEFORE.search(after) else None
        p = max(named) if named else (ago if YEAR_BEFORE.search(after) else base)
        return bool(p) and _near(s, stated, places, d, p)
    if not dollars and (m.group("pp") or m.group("bp")):
        return bool(base) and _change_fits(s, base, s.latest, stated, places)
    if mode in ("growth", "index"):
        s = _own_span(s, mode, clause[: m.start()], after, d)
        if s is None:
            return None
    bound = BOUND.search(before)
    if bound:
        return s.last > stated if bound.group(1) else s.last < stated
    if _near(s, stated, places, d, s.latest):
        return True
    # '$1,237m' and 'the terms of trade rose 2.3%' are the change, not the level.
    return bool(base) and s.change != "pp" and mode in ("balance", "level") and _change_fits(s, base, s.latest, stated,
                                                                                            places)


def _own_span(s: Series, mode: str, before: str, after: str, d: Data) -> Series | None:
    """The series over the span the words after a figure give it: 'and 1.9 per cent over the year' is the annual series
    of a quarterly one. None when there is no such series: the Wage Price Index's quarterly change is not here."""
    icp = ICP_CHANGE.fullmatch(s.key)
    if icp:
        span = "y" if OVER_YEAR.search(after) else icp.group(1)
        cur = "AD" if AUD_TERMS.search(after) else ("SDR" if SDR_TERMS.search(after) else icp.group(3))
        key = f"icp_{span}_{icp.group(2)}_{cur}"
        return s if key == s.key else (as_calculated(d.series[key], d) if key in d.series else None)
    annual = mode == "index" or s.basis.startswith("year-ended")
    if OVER_YEAR.search(after) and not annual:
        return d.series.get(ANNUAL_SERIES.get(s.key))
    over_quarter = OVER_QUARTER.search(re.sub(r"\byear to the \w+ quarter\b", "", after))
    if annual and over_quarter and not OVER_YEAR.search(before + after) and not re.search(r"\b(?:to|at|"
                                                                                          r"was)\s+$", before):
        quarterly = {v: k for k, v in ANNUAL_SERIES.items()}.get(s.key)
        return d.series.get(quarterly) if freq(s.latest) == "Q" else None
    return s


def _figures_hold(clauses: list[str], s: Series, mode: str, d: Data, date: str | None,
                  base: str | None) -> list[bool | None]:
    """_figure_holds for every figure the clauses give the indicator."""
    out = []
    for clause in map(without_ranges, clauses):
        found = sorted([*STATED.finditer(clause), *DOLLARS.finditer(clause)], key=lambda m: m.start())
        ends = [m.start() for m in found[1:]] + [len(clause)]
        out += [_figure_holds(m, clause, nxt, s, mode, d, date, base) for m, nxt in zip(found, ends)]
    return out


def _base(claim: str, s: Series, date: str | None) -> str | None:
    """The period a claimed move is measured from: an earlier one the claim names ('from 4.1 per cent in January'), the
    year before when it says so, or the one before the latest."""
    earlier = {p for p in _named(claim, s, date)[0] if p in s.values and p < s.latest}
    if earlier:
        return min(earlier)
    return s.year_ago() if YEAR_BEFORE.search(claim) else s.previous


def _band_holds(clauses: list[str], s: Series, d: Data, date: str | None) -> bool | None:
    """Whether inflation sits where the clauses say against the target band. Words such as 'elevated' are a judgement,
    so they can match but not be wrong, and nor is a claim that holds on the quarterly measure of the same thing."""
    text = " ".join(clauses)
    where, band = band_claim(text), target_band(d)
    if not where or not band or not s.key.startswith("cpi_m_") or DENIED.search(text):
        return None
    if story.against_band(s.last, band) == where:
        return True
    quarterly = d.series.get(QUARTERLY_SERIES.get(s.key))
    if quarterly is not None and story.against_band(as_at(quarterly, d, date)[0].last, band) == where:
        return None
    return False if BAND.search(without_ranges(text)) else None


def _test(clauses: list[str], claim: str, s: Series, mode: str, d: Data, date: str | None = None, rate: bool = False,
          decided: int | None = None) -> str | None:
    """'consistent', 'inconsistent' or None for a claim about a series as it stood. claim is the sentence up to the end
    of the indicator's clause, and clauses are what it says of the indicator, the first being that clause. Every part
    the data can test must hold for it to be consistent. It is inconsistent only when the data plainly settle it."""
    said = NOUN_MOVE.sub(" ", STATE.sub(" ", COMPARED.sub(" ", clauses[0])))
    if mode == "index" and re.search(rf"\b(?:to|at)\s+{_NUM}{_UNIT}(?![a-z])", said, re.I):
        # 'fell to 3.8 per cent' and 'stands at 3.8 per cent' state the annual rate itself, so it is read as a level.
        mode = "level"
    base = _base(claim, s, date)
    figures_hold = _figures_hold([COMPARED.sub(" ", c) for c in clauses], s, mode, d, date, base)
    if False in figures_hold:
        return None  # one that isn't may be revised since or measure something else, so nothing is judged on it
    band = _band_holds(clauses, s, d, date)
    held = [band] if band is not None else []
    if mode == "balance" and story.balance(s.last) != story.balance(0):
        # 'The deficit narrowed' is wrong of a balance in surplus, whatever the move.
        named = _named_balance(said)
        if named:
            held.append(named == ("surplus" if s.last > 0 else "deficit"))
    claimed, actual = _claim(said, s, mode, rate, base)
    if decided is not None:
        claimed = decided
    if (mode == "level" and actual == 0 and claimed in (1, -1) and _sign(s.diff(base, s.latest)) == claimed):
        # 4.67 to 4.74 shows as 4.7 both times: 'rose' is true of the unrounded figures and the shown ones say held,
        # so the claim is not judged either way, not even on its figure: 'fell to 66.5 per cent' marked as matching
        # beside 'was unchanged at 66.5%' would read as a contradiction.
        return None
    allowed = _allowed(said, s, mode, d, actual, rate)
    stated = True in figures_hold
    if stated:
        held.append(True)
    if claimed is not None and allowed and (stated or not figures_hold) and (mode != "index" or stated):
        # An index's direction is judged only beside its latest figure: without one, the period it moved over is not
        # known.
        if claimed in allowed:
            held.append(True)
        elif band is not False and _unsettled(said, claim, claimed, stated, s, mode, d, date, rate):
            return None
        else:
            held.append(False)
    if not held:
        return None
    return "consistent" if all(held) else "inconsistent"


def _unsettled(said: str, claim: str, claimed: int, stated: bool, s: Series, mode: str, d: Data, date: str | None,
               rate: bool) -> bool:
    """Whether a direction the latest move contradicts could still be true: over a time the sentence does not state, by
    a move too small to matter to it, or on growth over another span."""
    named = bool(_named(claim, s, date)[0])
    if UNSTATED_SPAN.search(said) and not named and not (mode != "level" and OVER_YEAR.search(claim)):
        return True
    if claimed == 0 and ROUGHLY.search(said):
        return True
    if freq(s.latest) == "M" and not (named or stated or re.search(r"\bmonth\b", claim, re.I)):
        return True  # 'the unemployment rate rose' does not say when, and a month is a short time
    if stated:
        return False
    if s.key == "wpi" and not OVER_YEAR.search(claim):
        return True  # it may be of growth over the quarter, which is not here
    other = d.series.get(ANNUAL_SERIES.get(s.key))
    if other is not None and rate:
        other = as_at(other, d, date)[0]
        other = _upto(other, s.latest)
        # 'GDP growth picked up' may be of growth over the year.
        return bool(other.previous) and claimed in (story.direction(other, other.previous, other.latest), None)
    return False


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


def _near(s: Series, v: float, dp: int, d: Data, p: str) -> bool:
    """A stated figure is the value in period p at the places it is written to. For a change calculated from rounded
    index levels, it may be any figure that, at the places it is written to, could round from a change the unrounded
    levels allow."""
    if _shows(s.values[p], v, dp):
        return True
    bounds = level_bounds(s, d, p)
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


def _states(clauses: list[str]) -> bool:
    """Whether the clauses state anything about the indicator that the data could be set beside."""
    text = NOUN_MOVE.sub(" ", " ".join(clauses))
    return bool(claimed_direction(text) is not None or UP.search(text) or FASTER.search(text) or SLOWER.search(text)
                or band_claim(text) or STATED.search(without_ranges(text)) or DOLLARS.search(text)
                or STANDS.search(text)
                or re.search(r"\bin (?:deficit|surplus)\b", text, re.I))


def _forecast(text: str, start: int, end: int, said: str) -> tuple[bool, str]:
    """Whether the sentence forecasts the indicator, and what the indicator's clause says before the forecast. A
    forecast in another clause is of something else, unless the indicator's own clause says nothing by itself
    ('inflation and activity are expected to ease') or goes on from it ('and inflation to ease')."""
    # Blanked rather than cut, so that places in the text still line up.
    plain = INTENTION.sub(lambda m: " " * len(m.group(0)), AGAINST_FORECAST.sub(lambda m: " " * len(m.group(0)), text))
    clause = len(text[:start]) - len(_clause_before(text[:start]))
    ahead = next((m for m in FORECAST.finditer(plain) if m.start() >= clause), None)
    if ahead and ahead.start() < start:
        return bool(FORECAST_SAYS.search(said)) and not FORECAST_OF_OTHER.search(plain[ahead.start(): start]), ""
    if re.match(r"\s*to\b", said) and FORECAST.search(plain[:start]):
        return True, ""
    if ahead is None:
        return False, said
    if ahead.start() < end + len(said):
        past = said[: ahead.start() - end]
        about = FORECAST_SAYS.search(text[ahead.end():]) and not FORECAST_OF_OTHER.search(plain[ahead.start():])
        return bool(about) and not _states([past]), past
    between = text[end: ahead.start()]
    joined = not said.strip() and not re.search(r"[,.;]|\b(?:that|there|this|it)\b", between)
    return (joined and not FORECAST_OF_OTHER.search(plain[ahead.start():])), said


def _published(text: str, s: Series, d: Data, date: str | None) -> Series | None:
    """For a forecast of a month or quarter whose figure is already out, the series up to that period, else None."""
    quarterly = d.series.get(QUARTERLY_SERIES.get(s.key))
    for x in (s, quarterly):
        found = {f"{m.group(3)}-{'Q%d' % ((_MONTH_NAMES.index(m.group(1)) + 1) // 3)}" if m.group(2) else
                 f"{m.group(3)}-{_MONTH_NAMES.index(m.group(1)) + 1:02d}"
                 for m in NAMED_PERIOD.finditer(text) if m.group(3)}
        years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", text)]
        if x is not None and found and found <= set(x.values) and max(years) <= int(max(found)[:4]):
            return _upto(x, max(found))
    return None


def _other_claim(rest: str, key: str, q: Quote, d: Data, section: str | None) -> str | None:
    """The verdict on another indicator the sentence goes on to give a figure for, or None when it gives none."""
    found = _subject(rest, d, section)
    if found is None or found[0].key == key or not STATED.search(predicate(rest, found[3])):
        return None
    v = check(dataclasses.replace(q, text=rest), d, section)
    return v and v.kind


def _on_both(q: Quote, d: Data, section: str | None) -> Verdict | None:
    """The verdict on a claim about headline and underlying inflation together: one only when it is the same for both,
    beside a figure for each."""
    first, second = (check(dataclasses.replace(q, text=BOTH.sub(name, q.text)), d, section)
                     for name in ("headline inflation", "underlying inflation"))
    if first is None or second is None:
        return None
    text = " ".join(v.text.split(". ")[0].removesuffix(".") + "." for v in (first, second))
    return Verdict(first.kind if first.kind == second.kind else "context", text, first.series)


def check(q: Quote, d: Data, section: str | None = None) -> Verdict | None:
    """The data's verdict on one quoted sentence, or None when no series here measures what it states.

    A claim about the past is tested against the data as they stood when the document was published, and against
    the period it names when that is not the latest. When newer data have come out since, the data line gives the newest
    figure as well. A forecast is never marked right or wrong. A possibility, a comparison with a forecast and a claim
    the data can't settle are shown beside the data, not judged. A claim over a span the series does not cover, on
    another basis or about a group or another economy has no data line, because one would be about something else.
    """
    if section == "budget":
        return None
    if BOTH.search(q.text):
        return _on_both(q, d, section)
    text = ASIDE.sub(lambda m: " " * len(m.group(0)), q.text.replace("\u00a0", " "))
    found = _subject(text, d, section)
    if found is None:
        return None
    shown_series, mode, start, end = found
    if different_measure(q.text.replace("\u00a0", " "), shown_series, start, end):
        return None
    before, said = text[:start], predicate(text, end)
    if shown_series.key.startswith("new_loans") and NUMBER_OF_LOANS.search(_clause_before(before)):
        # 'The number of loans fell 15.0% while the value fell 15.5%': the claim tested is the one about the value.
        value = VALUE_CLAUSE.search(text, end)
        if not value:
            return None
        end = value.end()
        said = predicate(text, end)
    if shown_series.key.startswith("real_") and not text[:end].endswith("s"):
        said = NAMED_MOVE.sub(" ", said)  # 'a real wage increase'
    if ICP_CHANGE.fullmatch(shown_series.key) and not _states([said]):
        # 'In Australian dollar terms, the index increased': the claim is the next clause's.
        index = re.compile(r"\bthe index\b").search(text, end)
        if index:
            end, said = index.end(), predicate(text, index.end())
    decision = DECISION.search(before) if shown_series.key == "cash_rate" else None
    decided = {"up": 1, "down": -1, "flat": 0}.get(next((k for k in ("up", "down", "flat")
                                                       if decision and decision.group(k)), None))

    forecast, past = _forecast(text, start, end, said)
    goes_on = _goes_on(text, end + len(said)) if past == said else []
    # What a later clause forecasts ('and is projected to rise further') is no part of the claim.
    clauses = [past, *(FORECAST.split(c, maxsplit=1)[0] if FORECAST.search(AGAINST_FORECAST.sub(" ", c)) else c
                       for c in goes_on)]
    if GOVERNED.search(before) or decision is None and INTENT.search(before) or _prices_in_general(shown_series, text):
        return None
    if forecast:
        done = _published(text, shown_series, d, q.date)
        if done is not None:
            return Verdict("context", story.sentence(latest_text(done, mode, stands=True)), done.key)
        return Verdict("forecast", story.sentence(latest_text(shown_series, mode, before=True)), shown_series.key)
    if not _states(clauses) and decided is None:
        return None
    if SET_AGAINST.search(COMPARED.sub(" ", AGAINST_FORECAST.sub(" ", text[end:]) if COMPARED.search(text[end:])
                                       else text[end:])):
        return None
    if OTHER_YEAR.search(" ".join(clauses)):
        return None

    # Judged on the changes calculated from the published levels; shown as the page shows them.
    s = as_calculated(shown_series, d)
    then, known = as_at(s, d, q.date)
    shown_then, _ = as_at(shown_series, d, q.date)
    # An ABS release can only be judged against data for the period it reports. When the release page and the Data
    # API are on different releases (a release hour, or one of them failed to update), the claim is shown, not judged.
    other_period = bool(q.period and freq(q.period) == freq(s.latest) and q.period != s.latest)
    # A release that reports the series' latest period, which the series' own release page dates later (the
    # Balance of Payments reports the terms of trade a day before the National Accounts): the data shown are the
    # period it reports, but whether they are what it reports cannot be confirmed.
    reported = bool(q.period and not other_period and q.period == s.latest and known == "then")
    if reported:
        then, shown_then = s, shown_series
    claim = text[:end] + past
    # A level now and a year before is what a move over the year, or a comparison with a year earlier, is about.
    over_year = spans(claim, then, mode) and bool(PAST_YEAR.search(claim) or YEAR_SPAN.search(claim))
    year_line = (mode in ("level", "index") and shown_then.year_ago() and not SPAN.search(claim)
                 and (over_year or YEAR_BEFORE.search(" ".join(clauses))))
    if (spans(claim, then, mode) and not year_line and not (band_claim(past) and not spans(past, then, mode))
            or _named(claim, then, q.date)[1]):
        return None  # a span, or a quarter for a monthly series, that the data here do not cover

    rate = mode == "growth" and names_rate(text, end)
    asserted = not (HYPOTHETICAL.search(claim) or DENIED.search(_clause_before(before) + past))
    judged = known != "unknown" and not other_period and not reported and asserted
    target = judged_on(claim, then, q.date, mode)
    result = None
    if judged and target is not None:
        result = _test(clauses, claim, target, mode, d, q.date, rate, decided)
    elif judged and spans(claim, then, mode) and band_claim(past):
        # 'Since the previous meeting, ... inflation remains elevated': where inflation sits now is still tested.
        result = {True: "consistent", False: "inconsistent"}.get(_band_holds([past], then, d, q.date))
    on = target if target is not None else then
    stated = _figures_hold(clauses, on, mode, d, q.date, _base(claim, on, q.date))
    if stated and set(stated) == {None}:
        return None  # its figures are over another span, such as a quarter's rise in wages
    if mode == "index" and not stated and result is None:
        return None  # 'wages rose' may be over the quarter
    if result == "inconsistent" and known == "then" and True in stated and release_of(s, d):
        # The stated figure still holds, so only the move differs. The earlier value may have been revised since the
        # document was published, and the data read here hold only the latest version of it.
        result = None
    if result == "inconsistent" and decision and decision.group("voted"):
        result = None  # 'three members voted to increase the cash rate target' may be the minority
    untested = RECORD.search(" ".join(clauses)) or any(
        claimed_direction(c) is not None and not STATED.search(c) and not DOLLARS.search(c) for c in clauses[1:])
    rest = text[end + len(past) + len("".join(goes_on)):]
    if result == "consistent" and (untested or _other_claim(rest, shown_series.key, q, d, section)
                                   in ("inconsistent", "context")):
        result = None  # a part that was not tested, or is wrong of another indicator, can't be said to match

    base = _base(claim, on, q.date)
    line = _data_line(shown_then, on, base, mode, clauses, bool(year_line), d)
    if result == "consistent":
        line += _rounding_clause(clauses, shown_then, on, d)
    parts = [story.sentence(line)]
    if shown_series.latest != on.latest:
        parts.append(_latest_figure(shown_series, mode))
    elif result is None and not year_line and mode in ("level", "index") and UNSTATED_SPAN.search(
            past) and on.year_ago():
        parts.append(f"It was {story.value(on, on.values[on.year_ago()])} a year earlier.")
    return Verdict(result or "context", " ".join(parts), shown_series.key)


def _data_line(shown: Series, on: Series, base: str | None, mode: str, clauses: list[str], over_year: bool,
               d: Data) -> str:
    """The figures that bear on the clauses, for the period the claim was read on and the one it moved from."""
    x, text = _upto(shown, on.latest), " ".join(clauses)
    if over_year and _grows(x, mode):
        return f"{_name(x)} {_moved_words(x, x.last, x.latest)}, {story.over_year(x)}"
    if over_year:
        return f"{_name(x)} was {story.value(x, x.last)} in {story.period(x.latest)}, {story.over_year(x)}"
    if base and base != x.previous and not _grows(x, mode):  # 'from 4.1 per cent in January'
        x = dataclasses.replace(x, values={p: x.values[p] for p in (base, x.latest)})
    band = target_band(d)
    where = (f", {story.against_band(x.last, band)} the {story.band_text(band)} target band"
             if x.key.startswith("cpi_m_") and band and band_claim(text) else "")
    pace = bool(FASTER.search(text) or SLOWER.search(text))
    exact = any(m.group("unit").lower() in ("m", "million") for m in DOLLARS.finditer(text))
    return latest_text(x, mode, before=pace, exact=exact, where=where,
                       stands=bool(where) and claimed_direction(STATE.sub(" ", text)) is None)


def _rounding_clause(clauses: list[str], shown: Series, on: Series, d: Data) -> str:
    """When a release's figure matches only within the rounding of the published index levels, what the levels give."""
    stated = figures(clauses[0])
    if level_bounds(on, d, on.latest) is None or not stated or any(_shows(on.last, v, dp) for v, dp in stated):
        return ""
    calc = round(on.last, stated[0][1])
    if _shows(shown.values[on.latest], calc, stated[0][1]):
        return " (from rounded index levels)"
    move = f"a {'rise' if calc > 0 else 'fall'} of {story.pct(abs(calc), stated[0][1])}" if calc else "no change"
    return f" ({move} on the published index levels)"
