"""Names and bases of ABS series taken from the ABS's own code labels.

The fixtures under tests/fixtures/r2data are the ABS Data API responses the workflow saved (labels as the ABS gives
them, rows from 2025-Q2 to 2026-Q3). The RBA series _finance also reads are small synthetic inputs."""
import json
import unittest
from pathlib import Path

from ausmacro import data, registry

FIXTURES = Path(__file__).parent / "fixtures" / "r2data"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def rba(title: str, units: str = "Per cent") -> dict:
    return {"title": title, "type": "Seasonally adjusted", "units": units, "observations": {"2026-10-31": 5.0}}


def finance() -> data.Data:
    credit = {sid: rba(f"Credit; {part}; 12-month ended growth") for sid, part in (
        ("DGFACH12", "Housing"), ("DGFACOH12", "Owner-occupier housing"), ("DGFACIH12", "Investor housing"),
        ("DGFACBNW12", "Business"), ("DGFACNW12", "Total"))}
    rates = {sid: rba("Lending rates; Housing credit; Outstanding", "Per cent per annum")
             for sid in ("FLRHOOTA", "FLRHOFTA")}
    raw = {"abs_housing_lending": fixture("abs_housing_lending_2025q2_to_2026q3.json"), "rba_credit": credit,
           "rba_housing_rates": rates,
           "rba_cash_rate": {"changes": [["2026-11-04", 0.25, 4.85]],
                             "latest": {"cash_rate_target": 4.85, "change": 0.25, "effective_date": "2026-11-04"}}}
    d = data.Data(raw=raw, manifest={}, registry=registry.load())
    data._finance(d)
    return d


class LendingNameTests(unittest.TestCase):
    def test_lending_names_say_the_figure_is_the_value_of_commitments(self):
        d = finance()
        # DATA_ITEM 'New loan commitments', MEASURE 'Value', LOAN_PURPOSE 'Total dwellings excluding refinancing'
        self.assertEqual(d["new_loans_q"].name, "New loan commitments (value, total dwellings excluding refinancing)")
        self.assertEqual(d["new_loans_owner_occupier_q"].name,
                         "New loan commitments (value, total dwellings excluding refinancing, owner occupier)")
        self.assertEqual(d["new_loans_investor_q"].name,
                         "New loan commitments (value, total dwellings excluding refinancing, investor)")

    def test_the_measure_comes_from_the_abs_label(self):
        lending = fixture("abs_housing_lending_2025q2_to_2026q3.json")
        lending["labels"]["MEASURE"]["FIN_VAL"] = "Number"
        d = finance()
        d.raw["abs_housing_lending"] = lending
        data._finance(d)
        self.assertIn("(number, ", d["new_loans_q"].name)
        self.assertTrue(d["new_loans_q"].basis.startswith("quarterly % change in number, "))


class SavingRatioBasisTests(unittest.TestCase):
    def build(self, measure_label="Ratio") -> data.Data:
        na = fixture("abs_national_accounts_2025q2_to_2026q3.json")
        na["labels"]["MEASURE"]["M7"] = measure_label
        raw = {"abs_national_accounts": na,
               "abs_business_investment": fixture("abs_business_investment_2025q2_to_2026q3.json")}
        d = data.Data(raw=raw, manifest={}, registry=registry.load())
        data._national_accounts(d)
        return d

    def test_basis_is_the_abs_measure_label(self):
        s = self.build()["saving_ratio"]
        # MEASURE M7 is labelled 'Ratio' and TSEST 20 'Seasonally Adjusted' by the ABS
        self.assertEqual(s.basis, "ratio, seasonally adjusted, quarterly")
        self.assertEqual(s.values["2026-Q3"], 5.1)

    def test_basis_follows_the_label(self):
        self.assertTrue(self.build("Percentage")["saving_ratio"].basis.startswith("percentage, "))


if __name__ == "__main__":
    unittest.main()
