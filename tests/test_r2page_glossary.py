"""Glossary pop-ups: definitions are the publisher's sentences, whole, with any cut shown; and a term's definition
opens only where the words carry that term's meaning. The entries are the ABS's own glossary text, saved in
tests/fixtures/r2page/glossary_entries.json."""
import json
import re
import unittest
from pathlib import Path

from ausmacro import glossary

FIXTURE = Path(__file__).parent / "fixtures" / "r2page" / "glossary_entries.json"
ENTRIES = json.loads(FIXTURE.read_text(encoding="utf-8"))["entries"]
CUT = "\u2026"


def term(tid: str) -> glossary.Term:
    return next(t for t in glossary.terms() if t.id == tid)


class WholeDefinitionTests(unittest.TestCase):
    def test_employed_keeps_every_criterion(self):
        # The entry is one sentence whose criteria are joined by semicolons; the old split at ";" cut it after
        # "less than four weeks ... reference week; or" and dropped four conditions and the fourth criterion.
        text = ENTRIES["employed"]["definition"]
        shown = glossary.excerpt(text, term("employed").mentions)
        self.assertEqual(shown, text + ".")
        for part in ("on strike or locked out", "on workers' compensation and expected to return to their job",
                     "Were owner managers who had a job, business or farm, but were not at work"):
            self.assertIn(part, shown)
        self.assertNotIn(CUT, shown)

    def test_trimmed_mean_keeps_the_method_and_marks_the_sentence_left_out(self):
        text = ENTRIES["trimmed_mean"]["definition"]
        shown = glossary.excerpt(text, term("trimmed_mean").mentions)
        # every step of the method, in the ABS's words, including the middle one the old filter removed
        for step in ("The CPI expenditure classes are ranked from lowest to highest",
                     "The seasonally adjusted relative weight of each expenditure class is calculated based on its "
                     "previous month contribution to the All groups CPI",
                     "The 'Trimmed mean' is calculated using a weighted average of percentage change from the "
                     "previous month (seasonally adjusted) from the middle 70 per cent of the distribution"):
            self.assertIn(step, shown)
        # the one sentence that does not mention the trimmed mean is left out, and the cut shows where it was
        self.assertNotIn("Both measures are derived using standard ABS seasonal adjustment techniques", shown)
        self.assertIn(f"first calculated from the June quarter 2002. {CUT} For further details", shown)

    def test_goods_component_lists_every_expenditure_class(self):
        text = ENTRIES["goods_component"]["definition"]
        shown = glossary.excerpt(text)
        classes = text.split("Comprises the expenditure classes:")[1].split(";")
        self.assertEqual(len(classes), 8)
        for c in classes:
            self.assertIn(c.strip(), shown)

    def test_first_home_buyers_keeps_its_exclusion(self):
        shown = glossary.excerpt(ENTRIES["first_home_buyers"]["definition"])
        self.assertIn("It excludes: internal refinance and external refinance of loans that were originally made to "
                      "first-home buyers.", shown)

    def test_a_cut_is_marked_and_whole_sentences_are_kept(self):
        text = "First sentence here. Second sentence here. " + "Long " * 300 + "end."
        self.assertEqual(glossary.excerpt(text), f"First sentence here. Second sentence here. {CUT}")
        self.assertEqual(glossary.excerpt("One. Two."), "One. Two.")

    def test_a_list_joined_by_semicolons_is_not_split(self):
        self.assertEqual(glossary.excerpt("It has two forms: one; or; two; or; three"),
                         "It has two forms: one; or; two; or; three.")
        # "e.g." does not end a sentence
        self.assertEqual(glossary.excerpt("Deficits arise in balances, e.g. balance on current account. Next one.",
                                          "balance on current"),
                         f"Deficits arise in balances, e.g. balance on current account. {CUT}")


def page_glossary() -> glossary.Glossary:
    return glossary.Glossary({t.id: glossary.Definition(t, "text", "https://example.org/", "Glossary", "ABS")
                              for t in glossary.terms()})


def marked(html: str) -> list[tuple[str, str]]:
    return re.findall(r'data-g="([^"]+)">([^<]*)</button>', html)


class SenseTests(unittest.TestCase):
    def test_full_employment_is_not_the_count_of_employed_people(self):
        G = page_glossary()
        out = G.mark("The Board is focused on its mandate to deliver price stability and full employment.")
        self.assertNotIn("employed", [t for t, _ in marked(out)])
        G.scope()
        self.assertIn(("employed", "Employment"), marked(G.mark("Employment rose by an estimated 17,900.")))

    def test_a_budget_deficit_is_not_a_balance_of_payments_deficit(self):
        G = page_glossary()
        out = G.mark("The underlying cash deficit in 2026–27 has improved by $6.5 billion.")
        self.assertNotIn("surplus_deficit", [t for t, _ in marked(out)])
        G.scope()
        self.assertIn(("surplus_deficit", "deficit"),
                      marked(G.mark("The current account was a deficit of $37.7 billion.")))

    def test_the_board_is_not_the_policy(self):
        G = page_glossary()
        self.assertEqual(marked(G.mark("The next Monetary Policy Board decision is due on Tuesday.")), [])
        G.scope()
        self.assertIn(("monetary_policy", "Monetary policy"),
                      marked(G.mark("Monetary policy is well placed to respond to developments.")))

    def test_credit_inside_a_series_name_is_passed_over_for_a_later_use(self):
        G = page_glossary()
        out = G.mark("Lending rates (housing credit, outstanding, owner-occupied) rose. Growth in housing credit "
                     "eased.")
        self.assertIn("Lending rates (housing credit, outstanding", out)
        self.assertIn('data-g="housing_credit">credit</button> eased', out)


if __name__ == "__main__":
    unittest.main()
