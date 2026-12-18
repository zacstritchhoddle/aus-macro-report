import unittest
from types import SimpleNamespace

from ausmacro import explain
from ausmacro.registry import Source

SENTENCES = [
    "This means lower interest rates for loans can encourage households to borrow more.",
    "In 2020 lower interest rates for loans encouraged households to borrow more.",
    "Lower interest rates for loans can encourage households to borrow more as they face lower repayments.",
    "The cash rate is the market interest rate for overnight loans between financial institutions.",
]


def fake_data(sentences=SENTENCES, explains=("cash_rate",)):
    src = Source("rba_explainer_x", "RBA", "Explainer: Transmission", "explainer", "https://example.org/x",
                 {"explains": list(explains)})
    return SimpleNamespace(registry={src.id: src}, raw={src.id: {"title": "Transmission", "sentences": sentences}},
                           url=lambda sid: "https://example.org/x")


class ExplainTests(unittest.TestCase):
    def test_a_fall_quotes_a_sentence_on_a_fall_that_stands_alone(self):
        e = explain.explain(fake_data(), "cash_rate", -1)
        self.assertEqual(e.sentence, SENTENCES[2])

    def test_with_no_sentence_on_the_move_the_definition_is_quoted(self):
        self.assertIsNone(explain.explain(fake_data(), "cash_rate", 1))
        self.assertIn(SENTENCES[3], explain.quote(fake_data(), "cash_rate", 1))

    def test_a_sentence_on_the_opposite_move_is_not_quoted(self):
        d = fake_data(["Lower interest rates increases aggregate demand and inflation by stimulating spending."])
        self.assertIsNone(explain.explain(d, "cash_rate", 1))
        self.assertIsNotNone(explain.explain(d, "cash_rate", -1))

    def test_only_explainers_listing_the_indicator_are_read(self):
        self.assertEqual(explain.quote(fake_data(explains=("wpi",)), "cash_rate", -1), "")

    def test_the_quote_is_cited_and_escaped(self):
        html = explain.quote(fake_data(["The cash rate is the rate on overnight loans <between> banks and others."]),
                             "cash_rate", 0)
        self.assertIn("&lt;between&gt;", html)
        self.assertIn('href="https://example.org/x"', html)
        self.assertIn("RBA, Transmission", html)


if __name__ == "__main__":
    unittest.main()
