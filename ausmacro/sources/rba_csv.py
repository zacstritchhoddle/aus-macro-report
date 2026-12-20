"""RBA statistical tables in CSV form, such as https://www.rba.gov.au/statistics/tables/csv/d1-data.csv.

Each file opens with header rows (Title, Description, Frequency, Type, Units, Source, Publication date,
Series ID), then one row per date. Series are picked by their RBA series ID.

A date given twice with different values for the same series makes the whole table unreadable (ValueError), so the
source keeps its last good data rather than taking one of the two values on a guess.
"""
from __future__ import annotations

import csv
import datetime as dt
import io

HEADER_ROWS = ("Title", "Description", "Frequency", "Type", "Units", "Source", "Publication date", "Series ID")


def _date(text: str) -> str | None:
    for fmt in ("%d/%m/%Y", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(text.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse(data: bytes) -> dict[str, dict]:
    """{series_id: {title, description, frequency, type, units, publication_date, observations {iso date: value}}}."""
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    head = {r[0]: r[1:] for r in rows if r and r[0] in HEADER_ROWS}
    if "Series ID" not in head:
        raise ValueError("no Series ID row in the table")
    out = {}
    for i, sid in enumerate(head["Series ID"]):
        if not sid:
            continue
        info = {k.lower().replace(" ", "_"): (head.get(k, [""] * (i + 1)) + [""])[i] for k in HEADER_ROWS[:-1]}
        pub = info.pop("publication_date")
        info["publication_date"] = _date(pub) if pub else None
        info["observations"] = {}
        out[sid] = info
    ids = head["Series ID"]
    for r in rows:
        if not r or r[0] in HEADER_ROWS:
            continue
        day = _date(r[0])
        if day is None:
            continue
        for i, cell in enumerate(r[1:]):
            if i < len(ids) and ids[i] and cell.strip():
                try:
                    value = float(cell)
                except ValueError:
                    continue  # ranges such as "17.00 to 17.50" in early cash rate rows
                held = out[ids[i]]["observations"].setdefault(day, value)
                if held is not value and held != value:
                    raise ValueError(f"{ids[i]} has two values for {day}: {held:g} and {value:g}")
    return out
