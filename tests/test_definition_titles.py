"""A definition opens under the words the reader tapped, so it never seems to be about something else."""
import re
import unittest

from ausmacro import glossary

TERMS = {t.id: t for t in glossary.terms()}


def cards(html: str) -> list[tuple[str, str]]:
    """Each tapped phrase in the text with the heading of the card its button opens, tags removed."""
    G = glossary.Glossary({k: glossary.Definition(t, "A definition.", "https://x.gov.au", "Glossary", "RBA")
                           for k, t in TERMS.items()})
    marked, popovers = "", ""
    for part in html.split("|"):  # each part is its own section of the page
        G.scope()
        marked += G.mark(part)
    popovers = G.popovers()
    out = []
    for target, words in re.findall(r'<button type="button" class="term" popovertarget="([^"]+)"[^>]*>(.*?)</button>', marked):
        card = re.search(rf'id="{target}-t">(.*?)</div>(.*?)<p>', popovers, re.S)
        out.append((words, re.sub("<[^>]+>", "", card[1]), re.sub("<[^>]+>", "", card[2])))
    return out


class DefinitionTitleTests(unittest.TestCase):
    def test_a_phrase_the_publisher_names_differently_keeps_the_readers_words(self):
        self.assertEqual(cards("Housing debt grew."), [("Housing debt", "Housing debt", "The RBA calls this “Lending and credit aggregates”.")])

    def test_words_inside_the_publishers_name_open_under_that_name(self):
        self.assertEqual(cards("The cash rate rose."), [("cash rate", "Cash rate target", "")])

    def test_two_phrases_for_one_term_each_open_under_their_own_words(self):
        self.assertEqual([c[:2] for c in cards("The trimmed mean rose.|Underlying inflation rose.|underlying inflation")],
                         [("trimmed mean", "Trimmed mean"), ("Underlying inflation", "Underlying inflation"),
                          ("underlying inflation", "Underlying inflation")])

    def test_over_the_year_needs_no_definition(self):
        self.assertEqual(cards("Wages rose 3.5% over the year."), [])


if __name__ == "__main__":
    unittest.main()
