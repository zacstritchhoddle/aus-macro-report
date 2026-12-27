"""Which official statements the page quotes, on made-up documents."""
import re
import unittest

from ausmacro import data, glossary, quotes, registry, report


def made_up(*said: str, publisher: str = "RBA") -> data.Data:
    """The latest figures show inflation up from 4.3% to 4.9%."""
    d = data.Data(raw={"rba_statement": {"title": "Statement", "date": "2026-12-08", "url": "https://x", "paragraphs": [],
                                         "sections": [{"paragraphs": list(said)}]}},
                  manifest={}, registry=registry.load())
    d.series["cpi_m_10001"] = data.Series("cpi_m_10001", "All groups CPI", {"2026-09": 4.3, "2026-10": 4.9}, "%",
                                          "year-ended % change, original, monthly", "abs_cpi_monthly")
    return d


ROSE = "Inflation rose in October and is above the 2–3 per cent target band."
FELL = "Inflation fell in October."
AHEAD = "Inflation is expected to ease to 2.4 per cent by the end of 2028."


class ShownTests(unittest.TestCase):
    def shown(self, d) -> str:
        return re.sub(r"<[^>]+>", " ", report.statements("inflation", quotes.collect(d), d, glossary.Glossary({})))

    def test_one_statement_a_publisher_and_one_the_data_test_comes_before_a_forecast(self):
        html = self.shown(made_up(AHEAD, ROSE))
        self.assertIn(ROSE, html)
        self.assertNotIn(AHEAD, html)
        self.assertIn("What the RBA said", html)

    def test_a_statement_that_only_repeats_published_figures_is_not_shown(self):
        # the figures come from the data they would be checked against, so they could only match
        self.assertEqual(self.shown(made_up("Inflation rose to 4.9 per cent in October.")), "")

    def test_a_figure_the_data_contradict_is_shown_first(self):
        html = self.shown(made_up(ROSE, FELL))
        self.assertIn(FELL, html)
        self.assertNotIn(ROSE, html)

    def test_a_cash_rate_decision_is_not_checked_against_itself(self):
        for said in ("the Board decided to leave the cash rate target unchanged at 4.85 per cent.",
                     "the Board decided to leave the cash rate target unchanged."):
            with self.subTest(said):
                d = made_up("At its meeting today, " + said)
                d.series["cash_rate"] = data.Series("cash_rate", "Cash Rate Target", {"2026-11": 4.85, "2026-12": 4.85},
                                                    "%", "end of month", "rba_cash_rate_target")
                self.assertEqual(report.statements("policy", quotes.collect(d), d, glossary.Glossary({})), "")

    def test_a_forecast_with_a_figure_is_shown_when_nothing_can_be_tested(self):
        self.assertIn(AHEAD, self.shown(made_up(AHEAD)))

    def test_a_statement_the_data_say_nothing_about_is_not_shown(self):
        self.assertEqual(self.shown(made_up("The Board discussed inflation at length.")), "")


class ReadsAloneTests(unittest.TestCase):
    def test_a_sentence_that_leans_on_the_one_before_is_left_out(self):
        for opening in ("But inflation rose.", "Meanwhile, inflation rose.", "At the same time, inflation rose.",
                        "Underlying inflation, however, rose."):
            with self.subTest(opening):
                self.assertEqual(quotes.collect(made_up(opening))["inflation"], [])

    def test_a_document_or_body_name_does_not_decide_the_section(self):
        # 'Monetary Policy' in the name of the statement or the Board is not a word about policy
        for said in ("Inflation is higher than in the November Statement on Monetary Policy.",
                     "The Monetary Policy Board noted that inflation rose."):
            with self.subTest(said):
                self.assertEqual(quotes.section_of(said), "inflation")


if __name__ == "__main__":
    unittest.main()
