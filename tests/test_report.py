"""Tests for the report's wording and layout helpers, and a build of the whole page from the fetched data when the
data folder is present (it is in the scheduled workflow, after the fetch)."""
import datetime as dt
import re
import unittest
from html import unescape

from ausmacro import data, glossary, quotes, report, story, verdict

HAVE_DATA = (data.DATA_ROOT / "manifest.json").exists()


class HelperTests(unittest.TestCase):
    def test_figures_reads_decimals_and_fractions(self):
        self.assertEqual(verdict.figures("rose 4.9 per cent, then 3¼ per cent"), [(4.9, 1), (3.25, 2)])
        self.assertEqual(verdict.figures("no figures here"), [])

    def test_size_ranks_a_move_against_the_series_own_moves(self):
        steps = [0.1, -0.1, 0.2, -0.1, 0.1, 0.3, -0.2, 0.1, 0.1, -0.1]
        values, v = {}, 4.0
        for i, step in enumerate(steps + [0.0]):
            values[f"2025-{i + 1:02d}"] = round(v, 1)
            v += step
        s = data.Series("x", "x", values, "%", "monthly", "test")
        last = list(values)
        s.values[last[-1]] = s.values[last[-2]] + 0.5
        self.assertEqual(story.size(s, last[-2], last[-1]), "large")
        s.values[last[-1]] = s.values[last[-2]] + 0.1
        self.assertEqual(story.size(s, last[-2], last[-1]), "small")
        s.values[last[-1]] = s.values[last[-2]] + 0.2
        self.assertEqual(story.size(s, last[-2], last[-1]), "moderate")

    def test_short_prints_a_forecast_as_published(self):
        self.assertEqual([report.short(v) for v in (2.75, 3.5, 4.0)], ["2.75", "3.5", "4"])

    def test_axis_covers_the_values_in_at_most_five_steps(self):
        for values, band in (([1.9, 4.9], (2, 3)), ([-37728, 1538], None), ([0.68, 0.71], None)):
            lo, hi, step = report.axis(values, band)
            self.assertLessEqual(lo, min(values))
            self.assertGreaterEqual(hi, max(values))
            self.assertLessEqual(round((hi - lo) / step), 5)

    def test_period_names(self):
        self.assertEqual(story.period("2026-10"), "October 2026")
        self.assertEqual(story.period("2026-Q3"), "the September quarter 2026")
        self.assertEqual(story.period("2026-12-17"), "17 December 2026")

    def test_mid_sentence_names(self):
        self.assertEqual(story.mid("Unemployment rate"), "the unemployment rate")
        self.assertEqual(story.mid("Wage Price Index"), "the Wage Price Index")


class ExcerptTests(unittest.TestCase):
    def test_excerpt_keeps_whole_sentences_up_to_the_limit_and_marks_the_cut(self):
        text = "First sentence here. Second sentence here. " + "Long " * 300 + "end."
        self.assertEqual(glossary.excerpt(text), "First sentence here. Second sentence here. \u2026")
        self.assertEqual(glossary.excerpt("One. Two."), "One. Two.")

    def test_excerpt_takes_the_sentences_that_mention_a_phrase_and_ends_with_a_full_stop(self):
        # Sentences end only at full stops: a semicolon joins items of one list, which stay together.
        text = ("Inflation is a rise in prices; The trimmed mean drops extremes. Another thing entirely. The trimmed "
                "mean is underlying inflation")
        self.assertEqual(glossary.excerpt(text, "trimmed mean"),
                         "Inflation is a rise in prices; The trimmed mean drops extremes. \u2026 The trimmed mean is "
                         "underlying inflation.")
        # a sentence that only introduces a list is left out, and the cut shows; a trailing semicolon becomes a full stop
        self.assertEqual(glossary.excerpt("It has two forms: one; two;"), "It has two forms: one; two.")


def sentences(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.;])\s+", text) if p.strip()]


def page_text(html: str) -> str:
    """The text a reader sees: no scripts, styles or tags, entities turned back into characters."""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S)
    return unescape(re.sub(r"<[^>]+>", " ", text))


# Words and marks that mean a value or a piece of markup failed to turn into text.
MISSING = re.compile(r"(?<![\w-])(None|nan|NaN|inf|Infinity|undefined|null)(?![\w-])|[{}\x00]")
SIGNED_ZERO = re.compile(r"(?<![\w.])[−-]\$?0(?:\.0+)?(?![\d.])")
TAG = re.compile(r"</?[a-zA-Z][^>]*>")


class PageTextCheckTests(unittest.TestCase):
    """The checks on the page's text, on made-up text, so they are known to see what they are meant to see."""

    def test_the_checks_find_missing_values_signed_zeros_and_leaked_tags(self):
        bad = ("<p>Employment grew nan% in None, and fell 15.5% in None. The balance was undefined; prices fell "
               "−0.0% and the deficit was −$0.0 billion {x}. &lt;p class=&quot;lede2&quot;&gt;</p>")
        text = page_text(bad)
        self.assertEqual([m.group(1) or m.group(0) for m in MISSING.finditer(text)],
                         ["nan", "None", "None", "undefined", "{", "}"])
        self.assertEqual(SIGNED_ZERO.findall(text), ["−0.0", "−$0.0"])
        self.assertEqual(TAG.findall(text), ['<p class="lede2">'])

    def test_the_checks_pass_ordinary_text(self):
        text = page_text("<p>Inflation fell 0.3% to −0.1%, nominal GDP was null-free and $0.0 billion; "
                         "in 2025-0 none.</p>")
        self.assertEqual(MISSING.findall(text), [])
        self.assertEqual(SIGNED_ZERO.findall(text), [])
        self.assertEqual(TAG.findall(text), [])


@unittest.skipUnless(HAVE_DATA, "no fetched data")
class BuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = data.load()
        cls.html = report.build(cls.d, dt.datetime(2026, 12, 20, 9, tzinfo=report.ZONE))

    def test_every_term_has_a_whole_definition_from_its_publisher(self):
        """Each definition is whole sentences of the publisher's entry (ended only at full stops), in the entry's
        order, with an ellipsis wherever a sentence of the entry is left out, and stops only where the next sentence
        would take it past the characters a definition is given on the page."""
        defs = glossary.definitions(self.d.raw, self.d.registry)
        self.assertEqual(set(defs), {t.id for t in glossary.terms()})
        strip = lambda x: x.strip().rstrip(".;,:")
        for k, v in defs.items():
            with self.subTest(term=k):
                self.assertTrue(v.url.startswith("https://"))
                entry = self.d.raw[v.term.source]["entries"][v.term.entry]["definition"]
                pieces = [strip(p) for p in glossary.SENTENCE_END.split(entry) if p.strip()]
                parts = [strip(p) for chunk in v.text.split(glossary.CUT) for p in glossary.SENTENCE_END.split(chunk)
                         if p.strip()]
                self.assertTrue(parts)
                self.assertTrue(v.text.endswith((".", glossary.CUT)))
                at = [pieces.index(p) for p in parts]
                self.assertEqual(at, sorted(at))
                self.assertEqual(glossary.CUT in v.text, at != list(range(len(pieces))))
                # The next sentence it could have taken is the next one that mentions the term's phrase, when the
                # term gives one and the entry has one (other sentences are left out whatever their length), and is
                # never one that only introduces a list.
                whole = [p.strip() for p in glossary.SENTENCE_END.split(entry) if p.strip()]
                mentions = (v.term.mentions or "").lower()
                could = ([i for i, p in enumerate(whole) if mentions and mentions in p.lower()]
                         or list(range(len(whole))))
                could = [i for i in could if not whole[i].rstrip(" .;").endswith(":")] or could[:1]
                after = [i for i in could if i > at[-1]]
                if after:
                    self.assertGreater(sum(len(whole[i]) + 1 for i in at) + len(whole[after[0]]), glossary.LIMIT)

    def test_every_section_with_a_quotable_source_has_quotes_that_are_cited_and_dated(self):
        found = quotes.collect(self.d)
        expected = {home for sid, home in quotes.ABS_RELEASES.items()
                    if sid in self.d.releases and self.d.releases[sid].key_statistics}
        icp = self.d.raw.get("rba_icp_release")
        if isinstance(icp, dict) and icp.get("paragraphs"):
            expected.add("commodities")
        self.assertTrue(expected)
        for section in sorted(expected):
            with self.subTest(section=section):
                self.assertTrue(found[section], f"no quotes for {section}")
        for sid, home in quotes.ABS_RELEASES.items():
            r = self.d.releases.get(sid)
            if r and r.key_statistics:
                with self.subTest(release=sid):
                    self.assertTrue(any(q.url == r.url for q in found[home]), f"nothing quoted from {sid}")
        for section, items in found.items():
            for q in items:
                self.assertTrue(q.url.startswith("https://"), q.text)
                self.assertTrue(q.document, q.text)
                self.assertRegex(q.date or "", r"^\d{4}-\d{2}-\d{2}$", q.text)

    def test_every_section_is_on_the_page(self):
        ids = ["summary", "inflation", "labour", "activity", "external", "policy", "outlook", "upcoming", "about"]
        if "rba_commodity_prices" in self.d.raw:
            ids.append("commodities")
        for pid in ids:
            self.assertIn(f'id="{pid}"', self.html)

    def test_current_account_matches_the_release_table(self):
        """The API series against the same series in the release's own workbook (ABS Table 4, seasonally adjusted)."""
        table = self.d.raw["abs_bop_table4"]["values"]
        api = self.d["current_account"].values
        if max(table) != max(api):
            self.skipTest("the workbook and the Data API are on different releases, as on a release day")
        shared = sorted(set(table) & set(api))
        self.assertTrue(shared)
        for p in shared:
            self.assertAlmostEqual(api[p], table[p], places=0, msg=p)

    def test_no_missing_values_signed_zeros_or_leaked_tags_reach_the_page(self):
        text = page_text(self.html)
        self.assertGreater(len(text.split()), 2000)
        self.assertEqual(MISSING.findall(text), [])
        self.assertEqual(SIGNED_ZERO.findall(text), [])
        self.assertEqual(TAG.findall(text), [])


if __name__ == "__main__":
    unittest.main()
