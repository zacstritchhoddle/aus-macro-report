"""The data builders' transforms (growth, period shifts, month ends, step series, averages) and the builders' choice
of codes and units, on small synthetic inputs whose answers are typed here."""
import unittest
from types import SimpleNamespace

from ausmacro import data
from ausmacro.data import Data, Series


def monthly(start: str, values: list[float]) -> dict[str, float]:
    out, p = {}, start
    for v in values:
        out[p] = v
        p = data.shift(p, 1)
    return out


def S(key, values, unit="%", basis="level", source="abs_labour_force", change="pp", decimals=1, name=None):
    return Series(key, name or key, values, unit, basis, source, change, decimals)


class TransformTests(unittest.TestCase):
    def test_growth_uses_the_period_lag_steps_back_and_skips_gaps(self):
        g = data.growth({"2026-01": 100.0, "2026-02": 110.0, "2026-03": 121.0}, 1)
        self.assertEqual(list(g), ["2026-02", "2026-03"])
        for v in g.values():
            self.assertAlmostEqual(v, 10.0)
        self.assertEqual(data.growth({"2026-01": 100.0, "2026-03": 110.0}, 1), {})
        y = data.growth({"2025-Q3": 100.0, "2025-Q4": 1.0, "2026-Q1": 1.0, "2026-Q2": 1.0, "2026-Q3": 102.0}, 4)
        self.assertAlmostEqual(y["2026-Q3"], 2.0)

    def test_shift(self):
        self.assertEqual(data.shift("2026-Q1", -1, years=True), "2025-Q1")
        self.assertEqual(data.shift("2026-Q1", -1), "2025-Q4")
        self.assertEqual(data.shift("2026-03", -1, years=True), "2025-03")
        self.assertEqual(data.shift("2026-12", 1), "2027-01")

    def test_month_end_takes_the_last_observation(self):
        self.assertEqual(data.month_end({"2026-01-30": 2.0, "2026-01-05": 1.0, "2026-02-27": 3.0}),
                         {"2026-01": 2.0, "2026-02": 3.0})

    def test_step_series_reads_the_level_in_force_at_month_end(self):
        changes = [["2026-01-15", 0.0, 3.6], ["2026-01-28", 0.25, 3.85], ["2026-03-04", 0.25, 4.1]]
        self.assertEqual(data.step_series(changes, ["2026-01", "2026-02", "2026-03"]),
                         {"2026-01": 3.85, "2026-02": 3.85, "2026-03": 4.1})

    def test_monthly_average_leaves_out_the_incomplete_latest_month(self):
        self.assertEqual(data.monthly_average({"2026-01-02": 1.0, "2026-01-30": 3.0, "2026-02-02": 5.0}),
                         {"2026-01": 2.0})

    def test_percentage_change_between_two_periods(self):
        s = S("x", {"a": 100.0, "b": 110.0}, change="pct")
        self.assertAlmostEqual(s.diff("a", "b"), 10.0)
        self.assertAlmostEqual(s.diff("b", "a"), -100 / 11)

    def test_typical_change_leaves_out_the_latest_move(self):
        steps = [1, 3] * 10 + [100]
        v, values = 0.0, {}
        for i, step in enumerate([0] + steps):
            v += step
            values[data.shift("2020-01", i)] = v
        self.assertEqual(S("x", values).typical_change(), 2.0)

    def test_window_keeps_its_start(self):
        s = S("x", {"2026-01": 1.0, "2026-02": 2.0, "2026-03": 3.0})
        self.assertEqual(s.window("2026-02").periods, ["2026-02", "2026-03"])

    def test_target_band(self):
        d = SimpleNamespace(raw={"rba_statement": {"paragraphs": [
            "Inflation is expected to be at the top of the 2\u20133 per cent target band in late 2027."]}})
        self.assertEqual(data.target_band(d), (2.0, 3.0))


class BuilderTests(unittest.TestCase):
    """The data builders on synthetic API rows: the codes they pick and the units they convert."""

    def lf(self, mult="0"):
        rows = []
        for code, v, unit in (("M13", 4.8, "PCT"), ("M12", 66.5, "PCT"), ("M16", 63.3, "PCT"),
                              ("M3", 14731.068 if mult == "3" else 14731068.0, "NUM"), ("M6", 750.0, "NUM")):
            for p in ("2026-10", "2026-11"):
                rows.append({"MEASURE": code, "TIME_PERIOD": p, "OBS_VALUE": str(v), "UNIT_MEASURE": unit,
                             "UNIT_MULT": mult if unit == "NUM" else "0", "TSEST": "20"})
        labels = {"MEASURE": {"M13": "Unemployment rate", "M12": "Participation rate", "M16": "Employment to "
                              "population ratio", "M3": "Employed persons", "M6": "Unemployed persons"},
                  "TSEST": {"20": "Seasonally Adjusted"}}
        d = Data(raw={"abs_labour_force": {"labels": labels, "rows": rows}}, manifest={}, registry={})
        data._labour(d)
        return d

    def test_labour_force_codes_and_thousands(self):
        d = self.lf("3")
        self.assertEqual(d["unemployment_rate"].last, 4.8)
        self.assertEqual(d["participation_rate"].last, 66.5)
        self.assertAlmostEqual(d["employed"].last, 14731068.0)

    def test_goods_balance_in_millions(self):
        goods = [{"DATA_ITEM": "170", "MEASURE": "M1", "TSEST": "20", "TIME_PERIOD": p, "OBS_VALUE": v,
                  "UNIT_MEASURE": "AUD", "UNIT_MULT": "6"} for p, v in (("2026-09", "2775"), ("2026-10", "1538"))]
        ca = [{"DATA_ITEM": "100", "MEASURE": "1", "TSEST": "20", "TIME_PERIOD": "2026-Q3", "OBS_VALUE": "-37728",
               "UNIT_MEASURE": "AUD", "UNIT_MULT": "6"}]
        lab = {"DATA_ITEM": {"170": "Balance on goods", "100": "Current account"}, "MEASURE": {"M1": "Current Prices",
               "1": "Current Prices"}, "TSEST": {"20": "Seasonally Adjusted"}}
        fx = {"observations": {"2026-10-01": 0.7, "2026-10-31": 0.7, "2026-11-02": 0.68}, "type": "Original",
              "title": "AUD/USD"}
        d = Data(raw={"abs_goods_trade": {"labels": lab, "rows": goods}, "abs_current_account": {"labels": lab,
                      "rows": ca}, "rba_exchange_rates": {"FXRUSD": fx, "FXRTWI": fx}}, manifest={}, registry={})
        data._external(d)
        self.assertEqual(d["goods_balance"].values, {"2026-09": 2775.0, "2026-10": 1538.0})
        self.assertEqual(d["current_account"].last, -37728.0)


if __name__ == "__main__":
    unittest.main()
