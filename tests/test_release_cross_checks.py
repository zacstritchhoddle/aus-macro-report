"""The fetched data against themselves and against the ABS's own release pages.

Each ABS release page states its key figures in words; the Data API publishes the same figures as series. They are
separate official outputs, so agreement between them is evidence that the builders picked the right codes, units
and periods, not a restatement of the code.

These tests read data/ and are written so that a true release can never fail them: patterns accept either
direction and carry the sign into the comparison, a release page and a series on different periods (a release
hour, or one source failed to update) are not compared, and a key statistic the ABS words in a way the pattern
does not read is left out. The ABS rounds its statements from unrounded data, while the API gives rounded figures,
so a figure exactly halfway between two printed values may be stated either way, and a move between two months
stated in whole $m may differ by $1m from the move between the API's whole-$m figures (see agrees()). So that they cannot pass by comparing nothing, at least five releases must be compared
whenever at least five are on the same period as their series.
"""
import re
import unittest
from decimal import ROUND_HALF_DOWN, ROUND_HALF_UP, Decimal

from ausmacro import data

HAVE_DATA = (data.DATA_ROOT / "manifest.json").exists()

UP = r"rose|grew|increased"
DOWN = r"fell|decreased|declined|contracted"
FIG = r"(\d+(?:\.\d+)?)"


def signed(word: str, figure: str) -> float:
    if re.fullmatch(UP, word):
        return float(figure)
    if re.fullmatch(DOWN, word):
        return -float(figure)
    raise AssertionError(f"not a direction word: {word}")


# (release, series, pattern on one of the release's key statistics, what the figure is)
#   level   the series' latest value, as the release prints it
#   change  a signed % change: group 1 the direction word, group 2 the figure; compared with the series' latest value
#   move    a signed $m move in the series: group 1 the direction word, group 2 the figure with commas
#   balance the series' latest value as a surplus or deficit in $ billion: group 1 the kind, group 2 the figure
CHECKS = [
    ("abs_cpi_release", "cpi_m_10001", rf"Consumer Price Index \(CPI\) ({UP}|{DOWN}) {FIG}%", "change"),
    ("abs_cpi_release", "cpi_m_999902", rf"Trimmed mean inflation was {FIG}%", "level"),
    ("abs_lf_release", "unemployment_rate",
     rf"^In seasonally adjusted terms\b.*\bunemployment rate\b[a-z ]*?\b(?:to|at) {FIG}%", "level"),
    ("abs_lf_release", "employment_to_population",
     rf"^In seasonally adjusted terms\b.*\bemployment-to-population ratio\b[a-z ]*?\b(?:to|at) {FIG}%", "level"),
    ("abs_wpi_release", "wpi", rf"\bWPI ({UP}|{DOWN}) {FIG}% over the twelve months", "change"),
    ("abs_na_release", "gdp_q", rf"Australian economy ({UP}|{DOWN}) {FIG}%", "change"),
    ("abs_na_release", "saving_ratio", rf"saving to income ratio [a-z ]*?\b(?:to|at) {FIG}%", "level"),
    ("abs_itgs_release", "goods_balance", rf"balance on goods ({UP}|{DOWN}) \$([\d,]+)m", "move"),
    ("abs_bop_release", "current_account", r"current account balance.*?\b(deficit|surplus) of \$(\d+(?:\.\d+)?)b",
     "balance"),
    ("abs_lending_release", "new_loans_q",
     rf"total number of new loan commitments for dwellings .*?\bthe value ({UP}|{DOWN}) {FIG}%", "change"),
]


def compare(how: str, m: re.Match, s: data.Series) -> tuple[float, float]:
    """(the figure the release states, the same figure from the series, at the release's precision)."""
    if how == "level":
        dp = len(m[1].partition(".")[2])
        return float(m[1]), round(s.last, dp)
    if how == "change":
        dp = len(m[2].partition(".")[2])
        return signed(m[1], m[2]), round(s.last, dp)
    if how == "move":
        return signed(m[1], m[2].replace(",", "")), round(s.last - s.values[s.previous])
    if how == "balance":
        dp = len(m[2].partition(".")[2])
        return (1 if m[1] == "surplus" else -1) * float(m[2]), round(s.last / 1000, dp)
    raise ValueError(how)


def roundings(value: float, dp: int) -> set[float]:
    """The figure at dp decimal places, rounded half up and half down from the decimal the API gives. The two
    differ only when the figure is exactly halfway, where the ABS, rounding its unrounded figure, may print
    either."""
    exact, step = Decimal(repr(float(value))), Decimal(1).scaleb(-dp)
    return {float(exact.quantize(step, rounding=r)) for r in (ROUND_HALF_UP, ROUND_HALF_DOWN)}


def agrees(how: str, m: re.Match, s: data.Series) -> bool:
    """Whether the release's statement is one the ABS could print from the series' true, unrounded figures."""
    stated, ours = compare(how, m, s)
    if how == "move":
        # Each month's balance is within $0.5m of the API's whole-$m figure, so the true move is within $1m of the
        # move between them, and the ABS's whole-$m statement of it within $1m too.
        return abs(stated - ours) <= 1
    figure = m[2] if how in ("change", "balance") else m[1]
    dp = len(figure.partition(".")[2])
    value = (Decimal(repr(float(s.last))) / 1000) if how == "balance" else s.last
    return stated in roundings(value, dp)


def cross_check(d: data.Data) -> tuple[int, list[tuple[str, str, str, float, float]]]:
    """How many releases are on the same period as their series, and for each key statistic read on those,
    (release, series, the statement, the figure it states, the same figure from the series, whether they agree)."""
    same_period, out = 0, []
    for release, key, pattern, how in CHECKS:
        r = d.releases.get(release)
        if r is None or key not in d.series:
            continue
        s = d[key]
        if r.period != s.latest:
            continue  # the page and the API are on different releases: nothing to compare
        same_period += 1
        found = [m for t in r.key_statistics if (m := re.search(pattern, t))]
        if found:  # otherwise worded in a way this pattern does not read
            out.append((release, key, found[0].string, *compare(how, found[0], s), agrees(how, found[0], s)))
    return same_period, out


@unittest.skipUnless(HAVE_DATA, "no fetched data")
class ReleaseKeyStatisticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = data.load()

    def test_release_key_statistics_match_the_api(self):
        same_period, results = cross_check(self.d)
        for release, key, text, stated, ours, ok in results:
            with self.subTest(release=release, series=key):
                self.assertTrue(ok, f"{text}: the release states {stated}, the API series gives {ours}")
        if same_period >= 5:
            self.assertGreaterEqual(len(results), 5, "too few key statistics could be read to check the API series")


class CrossCheckRuleTests(unittest.TestCase):
    """The cross-check itself, on made-up releases: it reads a fall as a fall, and leaves alone a release page that
    is on another period than its series."""

    @staticmethod
    def made_up(period, statement, values):
        d = data.Data(raw={}, manifest={}, registry={})
        d.series["gdp_q"] = data.Series("gdp_q", "Gross domestic product", values, "%", "quarterly % change", "x")
        d.releases["abs_na_release"] = data.Release("abs_na_release", "National Accounts", "https://x", period,
                                                    period, "2027-03-03", None, None, None, [statement])
        return d

    def test_a_release_that_reports_a_fall_is_compared_with_its_sign(self):
        d = self.made_up("2026-Q4", "The Australian economy fell 0.2% in seasonally adjusted chain volume measures.",
                         {"2026-Q3": 0.3, "2026-Q4": -0.21})
        self.assertEqual(cross_check(d), (1, [("abs_na_release", "gdp_q", d.releases["abs_na_release"]
                                                .key_statistics[0], -0.2, -0.2, True)]))

    def test_a_release_page_on_another_period_is_not_compared(self):
        d = self.made_up("2026-Q4", "The Australian economy grew 0.6% in seasonally adjusted chain volume measures.",
                         {"2026-Q2": 0.5, "2026-Q3": 0.3})
        self.assertEqual(cross_check(d), (0, []))

class RoundingTests(unittest.TestCase):
    """A true release that the API's rounded figures can only match within rounding is not failed: a current account
    balance exactly halfway between two printed $b figures, and a goods balance move stated from unrounded data."""

    @staticmethod
    def made_up(release, key, period, statement, values):
        d = data.Data(raw={}, manifest={}, registry={})
        d.series[key] = data.Series(key, key, values, "$m", "", "x")
        d.releases[release] = data.Release(release, release, "https://x", period, period, "2027-03-03", None, None,
                                           None, [statement])
        return d

    def bop(self, stated, balance):
        d = self.made_up("abs_bop_release", "current_account", "2026-Q3",
                         f"The current account balance, seasonally adjusted, fell $2.1b to a deficit of ${stated}b.",
                         {"2026-Q2": -35500.0, "2026-Q3": balance})
        return [r[-1] for r in cross_check(d)[1]]

    def itgs(self, stated, months):
        d = self.made_up("abs_itgs_release", "goods_balance", "2026-10",
                         f"The seasonally adjusted balance on goods increased ${stated}m in October.",
                         dict(zip(("2026-09", "2026-10"), months)))
        return [r[-1] for r in cross_check(d)[1]]

    def test_a_balance_halfway_between_two_printed_figures_may_be_stated_either_way(self):
        # -$37,650m is -$37.65b: the ABS's unrounded figure may round to $37.7b or $37.6b.
        self.assertEqual(self.bop("37.7", -37650.0), [True])
        self.assertEqual(self.bop("37.6", -37650.0), [True])
        self.assertEqual(self.bop("37.8", -37650.0), [False])
        # Not halfway: only one printed figure is possible.
        self.assertEqual(self.bop("37.7", -37660.0), [True])
        self.assertEqual(self.bop("37.6", -37660.0), [False])

    def test_a_move_from_unrounded_data_may_differ_by_one_million(self):
        self.assertEqual(self.itgs("1,237", (5000.0, 6236.0)), [True])
        self.assertEqual(self.itgs("1,236", (5000.0, 6236.0)), [True])
        self.assertEqual(self.itgs("1,235", (5000.0, 6236.0)), [True])
        self.assertEqual(self.itgs("1,238", (5000.0, 6236.0)), [False])
        self.assertEqual(self.itgs("1,234", (5000.0, 6236.0)), [False])

    def test_a_rate_halfway_between_two_printed_figures(self):
        d = self.made_up("abs_na_release", "gdp_q", "2026-Q3",
                         "The Australian economy grew 0.4% in seasonally adjusted chain volume measures.",
                         {"2026-Q2": 0.3, "2026-Q3": 0.35})
        self.assertEqual([r[-1] for r in cross_check(d)[1]], [True])
        d.series["gdp_q"].values["2026-Q3"] = 0.36
        d.releases["abs_na_release"].key_statistics[0] = d.releases["abs_na_release"].key_statistics[0].replace(
            "0.4", "0.3")
        self.assertEqual([r[-1] for r in cross_check(d)[1]], [False])


class PatternTests(unittest.TestCase):
    def test_patterns_read_both_directions(self):
        """The patterns are checked on made-up statements in both directions, so a falling release is read, not
        skipped or failed."""
        cases = {
            "The Consumer Price Index (CPI) fell 0.2%, down from 0.4%.": ("cpi_m_10001", -0.2),
            "The Consumer Price Index (CPI) rose 4.9%, up from 4.3%.": ("cpi_m_10001", 4.9),
            "The Australian economy fell 0.2% in seasonally adjusted chain volume measures.": ("gdp_q", -0.2),
            "The Australian economy grew 0.6% in seasonally adjusted chain volume measures.": ("gdp_q", 0.6),
            "The WPI fell 0.3% over the twelve months to the June quarter 2027.": ("wpi", -0.3),
            "In seasonally adjusted terms: The total number of new loan commitments for dwellings rose 2.0% in the "
            "December quarter 2026 while the value rose 4.1%.": ("new_loans_q", 4.1),
            "The seasonally adjusted balance on goods increased $1,237m in October.": ("goods_balance", 1237.0),
            "The current account balance, seasonally adjusted, rose $1.2b to a surplus of $2.5b.":
                ("current_account", 2.5),
            "In seasonally adjusted terms, in December 2026: the unemployment rate increased to 5.1%.":
                ("unemployment_rate", 5.1),
            "Household saving to income ratio rose to 5.6% from 5.1%.": ("saving_ratio", 5.6),
        }
        patterns = {key: (pattern, how) for _, key, pattern, how in CHECKS}
        dummy = data.Series("x", "x", {"2026-01": 0.0, "2026-02": 0.0}, "%", "", "x")
        for text, (key, expected) in cases.items():
            with self.subTest(text=text):
                pattern, how = patterns[key]
                m = re.search(pattern, text)
                self.assertIsNotNone(m)
                self.assertEqual(compare(how, m, dummy)[0], expected)


@unittest.skipUnless(HAVE_DATA, "no fetched data")
class CommittedDataTests(unittest.TestCase):
    """Names that come from the publishers' own labels for the codes the builders use, so a swapped code shows as a
    wrong name, and an identity any data must satisfy."""

    @classmethod
    def setUpClass(cls):
        cls.d = data.load()

    def test_names_match_the_codes(self):
        d = self.d
        # The name must start with what the code means; a unit or note the publisher adds to a label is not a swap.
        self.assertRegex(d["unemployment_rate"].name.lower(), r"^unemployment rate\b")
        self.assertRegex(d["participation_rate"].name.lower(), r"^participation rate\b")
        self.assertIn("housing", d["credit_housing"].name.lower())
        self.assertNotIn("business", d["credit_housing"].name.lower())
        self.assertIn("business", d["credit_business"].name.lower())
        self.assertIn("trimmed mean", d["cpi_m_999902"].name.lower())
        self.assertIn("weighted median", d["cpi_m_999903"].name.lower())
        self.assertGreater(d["employed"].last, 1e6)  # persons, not thousands

    def test_real_wages_deflate_by_the_cpi(self):
        """Real growth is close to wage growth less inflation (within half a point at these rates)."""
        d, n = self.d, 0
        for q, r in d["real_wpi"].values.items():
            w, c = d["wpi"].values[q], d["cpi_q_999901"].values[q]
            self.assertLess(abs(r - (w - c)), 0.5, q)
            n += 1
        self.assertGreater(n, 4)

    def test_population_implied_by_gdp_agrees_with_the_labour_force_population(self):
        """The page's population growth is GDP over GDP per capita. Checked against the inputs as published, not
        against the page's own formula: the two series are GDP and GDP per capita in chain volume terms (by the
        ABS's own labels), GDP in $ million and per capita in $, so their ratio is a population in persons, and
        that population is larger than the Labour Force survey's civilian population aged 15 and over (employed
        persons over the employment to population ratio) and grows at a rate within a point of it every year."""
        from ausmacro.sources import abs_api
        d = self.d
        raw, lab = d.raw["abs_national_accounts"]["rows"], d.raw["abs_national_accounts"]["labels"]
        self.assertEqual(lab["DATA_ITEM"]["GPM"].lower(), "gross domestic product")
        self.assertEqual(lab["DATA_ITEM"]["GPM_PCA"].lower(), "gdp per capita")
        self.assertEqual(lab["MEASURE"]["M1"].lower(), "chain volume measures")
        gdp, gdp_unit = (abs_api.series(raw, MEASURE="M1", DATA_ITEM="GPM"),
                         abs_api.unit(raw, MEASURE="M1", DATA_ITEM="GPM"))
        pc, pc_unit = (abs_api.series(raw, MEASURE="M1", DATA_ITEM="GPM_PCA"),
                       abs_api.unit(raw, MEASURE="M1", DATA_ITEM="GPM_PCA"))
        self.assertEqual((gdp_unit[0], pc_unit[0]), ("AUD", "AUD"))
        persons = {q: gdp[q] * 10 ** gdp_unit[1] / (pc[q] * 10 ** pc_unit[1]) for q in gdp if q in pc}
        emp, ratio = d["employed"].values, d["employment_to_population"].values
        aged_15 = {m: emp[m] / (ratio[m] / 100) for m in emp if m in ratio}

        def month(q):
            return f"{q[:4]}-{int(q[-1]) * 3:02d}"

        def year_before(q):
            return f"{int(q[:4]) - 1}{q[4:]}"

        levels = growths = 0
        for q, pop in persons.items():
            if month(q) in aged_15:
                self.assertGreater(pop, aged_15[month(q)], q)
                levels += 1
            if year_before(q) in persons:
                implied = (pop / persons[year_before(q)] - 1) * 100
                self.assertAlmostEqual(d["population_y"].values[q], implied, places=9, msg=q)
                if month(q) in aged_15 and month(year_before(q)) in aged_15:
                    lf = (aged_15[month(q)] / aged_15[month(year_before(q))] - 1) * 100
                    self.assertLess(abs(implied - lf), 1.0, q)
                    growths += 1
        self.assertGreater(levels, 4)
        self.assertGreater(growths, 4)

if __name__ == "__main__":
    unittest.main()
