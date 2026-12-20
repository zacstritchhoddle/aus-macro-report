"""What a move in an indicator means, quoted from the RBA's explainers.

Each explainer source in config/sources.toml lists the indicators it explains. For a move, the quote is the first
sentence in those explainers that names the indicator, next to a word for a move in the same direction. A sentence
that gives figures, asks a question or refers to a graph is passed over. When nothing matches, the section shows no
quote. Indicators whose direction has no single reading, such as a trade balance, are given the first sentence that
names them and says why they matter.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .data import Data
from .fmt import esc

# How the explainers name each indicator. Keys are the report's series keys.
NAMES: dict[str, str] = {
    "cpi_m_10001": r"inflation",
    "cpi_m_999902": r"inflation",
    "cpi_m_104101": r"inflation",
    "cpi_m_104104": r"inflation",
    "unemployment_rate": r"unemployment rate|unemployment",
    "participation_rate": r"participation rate|participation",
    "employment_to_population": r"employment",
    "employed": r"employment",
    "wpi": r"wages?|wage growth",
    "real_wpi": r"real wages?",
    "gdp_q": r"GDP|economic growth|economic activity|output",
    "gdp_y": r"GDP|economic growth|economic activity|output",
    "gdppc_y": r"GDP per (?:person|capita)|living standards",
    "tot": r"terms of trade",
    "aud_usd": r"exchange rate|Australian dollar",
    "cash_rate": r"cash rate|interest rates?",
    "real_cash_rate": r"cash rate|interest rates?",
    "mortgage_rate_outstanding": r"interest rates?|lending rates?",
    "credit_housing": r"credit|borrowing",
    "credit_business": r"credit|borrowing",
    "new_loans_q": r"borrowing|loans?",
    "goods_balance": r"trade balance|balance on goods",
    "current_account": r"current account",
}

# Indicators read without a direction: whether a move is good or bad depends on its cause.
UNDIRECTED = {"goods_balance", "current_account"}

# Indicators whose series is a rate of growth of a level (output, wages). The report passes the direction the rate
# moved, so a sentence must speak of the rate (faster or slower growth), not of the level: GDP growth slowing from
# 0.5% to 0.3% is still a rise in output, not 'a fall in economic activity'.
RATE_NAMES: dict[str, str] = {
    "gdp_q": r"economic growth|(?:GDP|output) growth|growth in (?:GDP|output|economic activity)",
    "gdp_y": r"economic growth|(?:GDP|output) growth|growth in (?:GDP|output|economic activity)",
    "gdppc_y": r"(?:GDP per (?:person|capita)) growth|growth in GDP per (?:person|capita)",
    "wpi": r"wages? growth|growth in wages",
    "real_wpi": r"real wages? growth|growth in real wages",
}

RISE = r"higher|rising|stronger|faster|an increase in|a rise in|increases in|rises in"
FALL = r"lower|falling|weaker|slower|a reduction in|a decrease in|a fall in|a decline in|reductions in|falls in"
RISES = r"rises?|rose|increases?|increased|grows?|grew|appreciates?|appreciated"
FALLS = r"falls?|fell|decreases?|decreased|declines?|declined|depreciates?|depreciated"
# A sentence that says what follows from the move, not one that only describes it.
EFFECT = (r"means?|suggests?|signals?|indicates?|leads?|results?|affects?|because|makes?|making|encourages?|"
          r"discourages?|adds?|supports?|reduces?|increases?|tends?|will|can|could|might")
# A sentence that says what the indicator is or why it matters.
WHY = r"is|are|records?|measures?|captures?|summarises?|refers? to|important|indicator"
SKIP = re.compile(r"\d|\?|\b(graph|figure|table|explainer|for example|see|in this example)\b", re.I)
# Sentences that lean on the one before them.
LEANS = re.compile(r"^(this|these|that|those|it|its|they|their|as a result|however|in turn|such|similarly|instead|"
                   r"in contrast|consequently|therefore|because of this|finally|also|but|and|so|then|one (?:example|reason)|to highlight|"
                   r"to help|in essence|for more|\w+(?: \w+)? (?:may|will|can) then)\b",
                   re.I)


@dataclass(frozen=True)
class Explanation:
    sentence: str
    title: str
    url: str

    def html(self) -> str:
        return (f'<span class="why">\u201c{esc(self.sentence)}\u201d <a href="{esc(self.url)}">'
                f'RBA, {esc(self.title)}</a></span>')


def _moves(sentence: str, name: str, direction: int) -> bool:
    """True when the sentence speaks of the indicator moving in the given direction, and of no move the other way.

    "Lower interest rates increases demand" is about a fall in interest rates: a verb after the name counts only when
    no word for a move stands before it.
    """
    before, after, other = (RISE, RISES, FALL) if direction > 0 else (FALL, FALLS, RISE)
    if re.search(rf"\b(?:{other})\b", sentence, re.I):
        return False
    # Only "Australia's" may stand between the move and the name: any other word ('cyclical unemployment', 'youth
    # unemployment') makes it another measure than the indicator.
    word = r"(?:australia(?:'|\u2019)s\s+)?"
    if re.search(rf"\b(?:{before})\s+(?:the\s+)?{word}(?:{name})\b", sentence, re.I):
        return True
    m = re.search(rf"\b(?:{name})\s+{word}(?:{after})\b", sentence, re.I)
    return bool(m and not re.search(rf"\b(?:{RISE}|{FALL})\s+(?:the\s+)?{word}$", sentence[:m.start()], re.I))


def _defines(sentence: str, name: str) -> bool:
    """True when the sentence opens on the indicator and says what it is or why it matters."""
    m = re.match(rf"(?:the\s+|an?\s+)?(?:[\w-]+\s+)?(?:{name})\b(.*)", sentence, re.I)
    return bool(m and re.search(rf"\b(?:{WHY})\b", m.group(1), re.I))


def explain(d: Data, key: str, direction: int) -> Explanation | None:
    """The first explainer sentence on a move in the given direction (1 up, -1 down), or on what the indicator is
    (0), or None."""
    name = NAMES.get(key)
    if name is None:
        return None
    if direction and key in RATE_NAMES:
        name = RATE_NAMES[key]
    for sid, src in d.registry.items():
        page = d.raw.get(sid)
        if src.kind != "explainer" or key not in (src.get("explains") or []) or not isinstance(page, dict):
            continue
        for s in page.get("sentences", []):
            if not 50 <= len(s) <= 280 or SKIP.search(s) or LEANS.match(s):
                continue
            if (_defines(s, name) if key in UNDIRECTED or direction == 0
                    else _moves(s, name, direction) and re.search(rf"\b(?:{EFFECT})\b", s, re.I)):
                title = page.get("title") or src.title.removeprefix("Explainer: ")
                return Explanation(s, title, d.url(sid))
    return None


def quote(d: Data, key: str, direction: int) -> str:
    """The explainer's sentence on a move in this direction, or else on what the indicator is, as HTML."""
    e = explain(d, key, direction) or (explain(d, key, 0) if direction else None)
    return e.html() if e else ""
