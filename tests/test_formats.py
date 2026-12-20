"""The parsers of the publishers' raw formats: the ABS Data API's SDMX-CSV, the RBA's statistical-table CSV and the
ABS's time-series workbooks.

The inputs are small and built here in each publisher's documented layout, so every expected value is typed from
the input and none is produced by the code under test.
"""
import datetime as dt
import io
import unittest
import zipfile

from ausmacro.sources import abs_api, abs_xlsx, rba_csv

# A labels=both response: each column header and each coded cell carry "code: label". One observation is blank and
# one series is in thousands, as the Labour Force employed series can be.
ABS_CSV = ("\ufeffDATAFLOW: Dataflow,MEASURE: Measure,FREQ: Frequency,TIME_PERIOD: Time Period,"
           "OBS_VALUE: Observation Value,UNIT_MEASURE: Unit of Measure,UNIT_MULT: Unit of Multiplier\n"
           "ABS:LF(1.0.0),M13: Unemployment rate,M: Monthly,2026-10,4.9,PCT: Percent,0: Units\n"
           "ABS:LF(1.0.0),M13: Unemployment rate,M: Monthly,2026-11,,PCT: Percent,0: Units\n"
           "ABS:LF(1.0.0),M3: Employed persons,M: Monthly,2026-11,14731.07,NUM: Number,3: Thousands\n").encode()


class AbsApiFormatTests(unittest.TestCase):
    def test_codes_in_rows_labels_apart_and_blank_observations_dropped(self):
        rows, labels = abs_api.parse_csv(ABS_CSV)
        self.assertEqual([(r["MEASURE"], r["TIME_PERIOD"], r["OBS_VALUE"]) for r in rows],
                         [("M13", "2026-10", "4.9"), ("M3", "2026-11", "14731.07")])
        self.assertEqual(labels["MEASURE"], {"M13": "Unemployment rate", "M3": "Employed persons"})
        self.assertNotIn("OBS_VALUE", labels)
        self.assertNotIn("TIME_PERIOD", labels)

    def test_unit_and_multiplier(self):
        rows, _ = abs_api.parse_csv(ABS_CSV)
        self.assertEqual(abs_api.unit(rows, MEASURE="M3"), ("NUM", 3))
        self.assertEqual(abs_api.unit(rows, MEASURE="M13"), ("PCT", 0))

    def test_series_selects_on_every_code_given(self):
        rows, _ = abs_api.parse_csv(ABS_CSV)
        self.assertEqual(abs_api.series(rows, MEASURE="M13"), {"2026-10": 4.9})
        self.assertEqual(abs_api.series(rows, MEASURE="M3"), {"2026-11": 14731.07})

    def test_two_observations_for_one_period_is_an_error(self):
        rows = [{"MEASURE": "M13", "TIME_PERIOD": "2026-10", "OBS_VALUE": "4.9"},
                {"MEASURE": "M13", "TIME_PERIOD": "2026-10", "OBS_VALUE": "5.0"}]
        with self.assertRaisesRegex(ValueError, "more than one observation"):
            abs_api.series(rows, MEASURE="M13")


# Table F1's layout: a title row, the header rows, then one row per day written day first.
RBA_CSV = ("\ufeffF1 INTEREST RATES AND YIELDS - MONEY MARKET,,\n"
           "Title,Cash Rate Target,Interbank Overnight Cash Rate\n"
           "Description,Cash Rate Target,Interbank Overnight Cash Rate\n"
           "Frequency,Daily,Daily\nType,Original,Original\nUnits,Per cent,Per cent\n,,\n,,\n"
           "Source,RBA,RBA\nPublication date,03-Dec-2026,03-Dec-2026\nSeries ID,FIRMMCRTD,FIRMMCRID\n"
           "02/01/2026,3.60,3.59\n13/01/2026,3.60,\n").encode()


class RbaCsvFormatTests(unittest.TestCase):
    def test_day_first_dates_and_columns(self):
        t = rba_csv.parse(RBA_CSV)
        self.assertEqual(t["FIRMMCRTD"]["observations"], {"2026-01-02": 3.6, "2026-01-13": 3.6})
        self.assertEqual(t["FIRMMCRID"]["observations"], {"2026-01-02": 3.59})
        self.assertEqual(t["FIRMMCRTD"]["publication_date"], "2026-12-03")
        self.assertEqual(t["FIRMMCRID"]["title"], "Interbank Overnight Cash Rate")
        self.assertEqual(t["FIRMMCRTD"]["frequency"], "Daily")


def xlsx(series_id: str, frequency: str, rows: list[tuple[dt.date, float]]) -> bytes:
    """A minimal ABS time-series workbook: an Index sheet and a Data1 sheet with the series' header rows and one row
    per period, each dated by an Excel serial day."""
    def cell(ref, v):
        return f'<c r="{ref}" t="str"><v>{v}</v></c>' if isinstance(v, str) else f'<c r="{ref}"><v>{v}</v></c>'
    meta = [("Unit", "$ Millions"), ("Series Type", "Seasonally Adjusted"), ("Data Type", "FLOW"),
            ("Frequency", frequency), ("Collection Month", "3"), ("Series Start", "x"), ("Series End", "x"),
            ("No. Obs", str(len(rows))), ("Series ID", series_id)]
    xml = ['<row r="1">' + cell("A1", "Title") + cell("B1", "Current account") + "</row>"]
    xml += [f'<row r="{i}">' + cell(f"A{i}", k) + cell(f"B{i}", v) + "</row>" for i, (k, v) in enumerate(meta, 2)]
    for i, (day, v) in enumerate(rows, 11):
        xml.append(f'<row r="{i}">' + cell(f"A{i}", (day - dt.date(1899, 12, 30)).days) + cell(f"B{i}", v) + "</row>")
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rel}><sheets><sheet name="Index" sheetId="1" r:id="rId1"/>'
                                      f'<sheet name="Data1" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData/></worksheet>")
        z.writestr("xl/worksheets/sheet2.xml", f"<worksheet {ns}><sheetData>{''.join(xml)}</sheetData></worksheet>")
    return buf.getvalue()


class AbsXlsxTests(unittest.TestCase):
    """ABS workbooks date each quarter by the first day of its last month."""

    def test_quarters_and_months(self):
        book = xlsx("A3534970K", "Quarter", [(dt.date(2026, 6, 1), -32828.0), (dt.date(2026, 9, 1), -37728.0),
                                             (dt.date(2026, 12, 1), -1.0)])
        self.assertEqual(abs_xlsx.series(book, "A3534970K"), {"2026-Q2": -32828.0, "2026-Q3": -37728.0,
                                                              "2026-Q4": -1.0})
        book = xlsx("A1", "Month", [(dt.date(2026, 1, 1), 1.0), (dt.date(2026, 10, 1), 2.0)])
        self.assertEqual(abs_xlsx.series(book, "A1"), {"2026-01": 1.0, "2026-10": 2.0})
        with self.assertRaises(KeyError):
            abs_xlsx.series(book, "A2")


if __name__ == "__main__":
    unittest.main()
