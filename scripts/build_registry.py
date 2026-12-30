"""
Read the full state EMS registry into one table, including the columns the
first version of this project ignored.

The state's "ambulance" document is titled "Ambulance and Advanced Life Support
FIRST RESPONSE Services". Each entry has a Service Type (Ambulance or First
Responder) and a Num Ambulances count. A first responder can treat a patient but
cannot take them to hospital, so it does not end an ambulance desert. Earlier
versions counted every entry as an ambulance; this table is the fix.

Inputs:  the two DOH registry PDFs in data/raw/
Output:  data/processed/registry.csv, one row per in-state agency, keyed by the
         state's own agency code
"""

import csv
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

from build_ems_station_density import (
    COUNTY_HEADER_RE, DOH_PDFS, FOOTER_MARKER, OUT_OF_STATE_RE,
    count_agencies_by_county, extract_agency_records, find_service_id_column_start,
    group_rows_global, load_fips, split_name_id,
)

PROCESSED = Path(__file__).resolve().parent.parent / "data" / "processed"
OUT_CSV = PROCESSED / "registry.csv"
FIELDS = ["agency_code", "list", "service_type", "ambulances", "level_of_care",
          "ownership", "license_type", "expires", "county", "county_fips",
          "agency_name", "street", "city"]
# A placeholder the state left in its own published list.
NOT_REAL = {"Test CME Agency"}
SERVICE_TYPES = {"Ambulance", "First Responder"}


def cells(chars: list, left_x: float) -> dict[str, str]:
    """Split the right-hand side of a row into its three fixed columns."""
    bounds = {"mid": (left_x - 4, 341), "right": (341, 415), "far": (415, 999)}
    return {k: "".join(c["text"] for c in chars if lo <= c["x0"] < hi).strip()
            for k, (lo, hi) in bounds.items()}


def service_details(pdf_path: Path) -> dict[str, dict]:
    """Service type, ambulance count, level of care and ownership by agency code."""
    details: dict[str, dict] = {}
    with pdfplumber.open(pdf_path) as pdf:
        x = find_service_id_column_start(pdf)
        current, row_no = None, 0
        for page in pdf.pages:
            for _, chars in group_rows_global(page):
                text = "".join(c["text"] for c in chars)
                if text.startswith(FOOTER_MARKER):
                    continue
                if COUNTY_HEADER_RE.match(text) or OUT_OF_STATE_RE.match(text):
                    current = None
                    continue
                name, code = split_name_id(chars, x)
                if name is not None:
                    current, row_no = code, 0
                    details[code] = {"license_type": cells(chars, x)["right"]}
                    continue
                if current is None:
                    continue
                row_no += 1
                c = cells(chars, x)
                if row_no == 1:
                    details[current] |= {"service_type": c["mid"], "expires": c["right"]}
                elif row_no == 2:
                    details[current] |= {"ownership": c["mid"], "level_of_care": c["right"],
                                         "ambulances": c["far"]}
    return details


def read_pdf(which: str) -> list[dict]:
    """All in-state rows of one registry PDF."""
    pdf = DOH_PDFS[which]
    records = extract_agency_records(pdf)
    counts = Counter(r["county"] for r in records)
    assert counts == Counter(count_agencies_by_county(pdf)), f"{which}: county counts differ"
    info = service_details(pdf) if which == "ambulance_als" else {}
    # The basic-life-support list is titled "Non-Transporting" and has no
    # service-type or ambulance column.
    default = {} if info else {"service_type": "First Responder", "ambulances": "0"}
    return [{**dict.fromkeys(FIELDS, ""), **r, **default, **info.get(r["agency_code"], {}),
             "list": which} for r in records
            if r["county"] != "Out Of State" and r["agency_name"] not in NOT_REAL]


def main() -> None:
    fips = {k.removesuffix(" County"): v for k, v in load_fips().items()}
    with ProcessPoolExecutor(2) as pool:
        rows = [r for part in pool.map(read_pdf, DOH_PDFS) for r in part]
    for r in rows:
        r["county_fips"] = fips[r["county"]]
        if r["service_type"] == "First Responder" and not r["ambulances"]:
            r["ambulances"] = "0"
    als = [r for r in rows if r["list"] == "ambulance_als"]
    bad = [r for r in als if r["service_type"] not in SERVICE_TYPES]
    assert not bad, f"{len(bad)} entries did not parse, e.g. {bad[:2]}"
    codes = [r["agency_code"] for r in rows]
    assert len(codes) == len(set(codes)), "agency codes are not unique"
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    amb = [r for r in als if r["service_type"] == "Ambulance"]
    print(f"{len(rows)} agencies -> {OUT_CSV.name}")
    print("  ambulance/ALS list:", dict(Counter(r["service_type"] for r in als)))
    print("  'Ambulance' entries with 0 or no ambulance count:",
          sum(r["ambulances"] in ("", "0") for r in amb))
    print("  ambulances in total:", sum(int(r["ambulances"] or 0) for r in amb))
    print("  ownership:", dict(Counter(r["ownership"] for r in amb)))
    print("  level of care:", dict(Counter(r["level_of_care"] for r in amb)))


if __name__ == "__main__":
    main()
