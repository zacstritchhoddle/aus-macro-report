"""Treasury sentences that the stored Budget 2026-27 and MYEFO 2026-27 data hold wrongly: table rows (one with "*"
for data not available), lettered table notes, halves of sentences cut where a line opens with "Australia's", and a
heading joined to the sentence after it.

The stored items (tests/fixtures/r2data/treasury_2026-27_stored_sentences.json) are copied verbatim from
data/treasury_*.json. Here they are laid out as the PDFs lay them out (body pages with running heads, lines wrapped
to the text width, rows and notes on their own lines, a sentence wrapped so that "Australia's" opens a line), made
into a PDF and read back with production extraction (fetch._pdf_text). Where the stored data keep only the second
half of a sentence, the first half is written here (marked LEAD_IN); the assertions are on the stored text. Run
under the parser that stored them (commit ea0848d), these layouts give every stored item named here."""
import json
import re
import textwrap
import unittest
from pathlib import Path

from ausmacro.sources import forecasts
from test_forecasts_pipeline import production_text

STORED = json.loads((Path(__file__).parent / "fixtures" / "r2data" / "treasury_2026-27_stored_sentences.json")
                    .read_text())
B, M = STORED["budget"], STORED["myefo"]
BUDGET_WIDTH, MYEFO_WIDTH = 90, 86


def wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width)


def notes(*items: str) -> list[str]:
    return [line for item in items for line in wrap(item, BUDGET_WIDTH)]


def bond_rows(text: str) -> tuple[str, list[str], str]:
    head, rest = text.split("(a) ", 1)
    rows = re.findall(r"\d\.\d\d \d\d-\w{3}-\d\d [\d,]+ Twice yearly \d\d-\w{3} \d\d-\w{3}", rest)
    return head + "(a)", rows, rest[rest.index("a) "):]


def outcome_rows(text: str) -> tuple[list[str], list[str], str]:
    head, rest = re.match(r"(.*? Cash surplus) (2027-28.*)", text).groups()
    rows = re.findall(r"\d{4}-\d\d \(e\) [-\d,]+ [-\d,]+ [-\d,]+(?: na){6}", rest)
    return wrap(head, 60), rows, rest[rest.index("a) "):]


# The first halves of sentences the stored data keep only the second half of, written to fill a line
LEAD_IN = {
    "199": "This Budget provides further funding over the next five years for the states and territories to support",
    "1309": "The Government is continuing to invest in a reliable, affordable and low-emissions future for",
    "1339": "These reforms to negative gearing and capital gains tax are the most significant changes to",
    "1699": "Lower investor demand and a larger share of homes for owner-occupiers support housing supply, building",
    "2764": "Export Finance Australia manages, on the Commonwealth's behalf, the National Interest Account for",
    "183": "The Government is providing $11.3 million to establish the Office of Artificial Intelligence to set",
    "264": "The Government is providing $9.0 million over two years to extend and expand access to the",
}


def cut_at_line_start(lead: str, rest: str, width: int) -> list[str]:
    """A sentence whose second half opens a line, as the PDF breaks it."""
    return [lead] + wrap(rest, width)


def budget_pages() -> list[list[str]]:
    row_1109, star_1109 = re.match(r"(.*\* \*) (\*Data.*)", B["1109"]).groups()
    labels_1081 = ["Effect of parameter and other variations(c)", "Total parameter and other variations",
                   "2026-27 Budget underlying cash"]
    bond_head, bonds, bond_note = bond_rows(B["2357"])
    outcome_head, outcomes, outcome_note = outcome_rows(B["3650"])
    fragments = [line for key in ("199", "1309", "1339", "1699", "2764")
                 for line in wrap("Spending is targeted to areas of greatest need.", BUDGET_WIDTH)
                 + cut_at_line_start(LEAD_IN[key], B[key], BUDGET_WIDTH)]
    return [
        ["BUDGET STRATEGY AND OUTLOOK", "BUDGET PAPER NO. 1", "12 May 2026"],
        ["Statement 3: Fiscal Strategy and Outlook | Page 88"]
        + labels_1081 + [re.search(r"\*Data.*", B["1081"]).group()]
        + notes(B["1082"], B["1083"], B["1084"]) + wrap(B["1085"], BUDGET_WIDTH),
        ["Page 90 | Statement 3: Fiscal Strategy and Outlook"] + wrap(B["1108"], BUDGET_WIDTH)
        + ["Table 3.5: Reconciliation of total payments estimates", "Estimates Projections",
           "2025\u201326 2026\u201327 2027\u201328 2028\u201329 2029\u201330", "$m $m $m $m $m",
           row_1109, star_1109] + notes(B["1110"], B["1111"], B["1112"], B["1113"]) + wrap(B["1114"], BUDGET_WIDTH),
        ["Statement 7: Debt Statement | Page 241"] + wrap(B["2356"], BUDGET_WIDTH) + [bond_head] + bonds
        + notes(bond_note) + wrap(B["2358"], BUDGET_WIDTH),
        ["Page 330 | Statement 10: Historical Australian Government Data"] + outcome_head + outcomes
        + notes(outcome_note, B["3651"]),
        ["Statement 1: Budget overview | Page 12"] + fragments
        + ["Strengthening our defence"] + wrap(B["581"], BUDGET_WIDTH)
        + ["Simplifying trade"] + wrap(B["1866"], BUDGET_WIDTH),
    ]


def myefo_pages() -> list[list[str]]:
    return [
        ["MID-YEAR ECONOMIC AND FISCAL OUTLOOK 2026\u201327", "December 2026"],
        ["Part 1: Overview | Page 30"] + wrap(M["182"], MYEFO_WIDTH)
        + cut_at_line_start(LEAD_IN["183"], M["183"], MYEFO_WIDTH),
        ["Page 31 | Part 1: Overview"] + wrap(M["257"], MYEFO_WIDTH)
        + ["Unlocking more grants to deliver crisis and transitional accommodation"]
        + wrap(M["258"].split("accommodation ", 1)[1], MYEFO_WIDTH) + wrap(M["263"], MYEFO_WIDTH)
        + cut_at_line_start(LEAD_IN["264"], M["264"], MYEFO_WIDTH)
        + ["Superannuation"] + wrap(M["197"], MYEFO_WIDTH),
    ]


class TreasurySentenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.budget = forecasts.treasury_sentences(production_text(budget_pages()))
        cls.myefo = forecasts.treasury_sentences(production_text(myefo_pages()))

    def test_table_rows_are_not_sentences(self):
        for key in ("1081", "1109", "2357", "3650"):
            with self.subTest(stored=B[key][:60]):
                self.assertFalse(any(s.startswith(B[key][:40]) for s in self.budget))
        for s in self.budget:
            with self.subTest(sentence=s[:60]):
                self.assertNotRegex(s, r"\* \*|\*Data|Twice yearly|\bna na\b|^Effect of parameter")

    def test_lettered_notes_are_not_sentences(self):
        for key in ("1082", "1083", "1084", "1110", "1111", "1112", "1113", "3651"):
            with self.subTest(stored=B[key][:60]):
                self.assertNotIn(B[key], self.budget)
        self.assertFalse(any(re.match(r"\(?[a-z]\)\s", s) for s in self.budget))

    def test_prose_around_tables_is_kept(self):
        for key in ("1085", "1108", "1114", "2356", "2358"):
            with self.subTest(stored=B[key][:60]):
                # The stored 1114 keeps the space pypdf left where "2025–26" broke across a line
                self.assertIn(B[key].replace("\u2013 ", "\u2013"), self.budget)

    def test_a_sentence_cut_where_australias_opens_a_line_is_kept_whole(self):
        for doc, stored, out in (("budget", B, self.budget), ("myefo", M, self.myefo)):
            for key in ("199", "1309", "1339", "1699", "2764", "183", "264"):
                if key not in stored or key not in LEAD_IN:
                    continue
                with self.subTest(document=doc, stored=stored[key][:60]):
                    self.assertNotIn(stored[key], out)
                    self.assertIn(f"{LEAD_IN[key]} {stored[key]}", out)

    def test_a_sentence_opening_with_australias_after_a_heading_is_kept_alone(self):
        self.assertIn(B["581"], self.budget)
        self.assertIn(B["1866"], self.budget)
        self.assertIn(M["197"], self.myefo)

    def test_a_heading_is_not_joined_to_the_next_sentence(self):
        self.assertNotIn(M["258"], self.myefo)
        self.assertIn(M["258"].split("accommodation ", 1)[1], self.myefo)
        self.assertIn(M["257"], self.myefo)
        self.assertIn(M["263"], self.myefo)
        self.assertFalse(any(s.startswith("Unlocking more grants") for s in self.myefo))


if __name__ == "__main__":
    unittest.main()
