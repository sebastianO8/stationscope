"""
Download every New York ambulance organisation from the federal provider
registry (NPPES, the NPI registry run by CMS).

Why this source: the state registry prints one address per agency, and for
about a third of ambulance agencies it is a PO box, which cannot be mapped.
NPPES stores two addresses per organisation -- a MAILING address and a
practice LOCATION -- so an agency that is only a PO box in the state list
often has a street address here.

Limits worth knowing: entries are self-reported by the agency, some are years
old (`last_updated` is kept for that reason), and a "practice location" can
still be an office or a billing address. It is evidence, not proof.

Output: data/raw/nppes_ny_ambulance_<date>.csv   (one row per NPI)
Source: https://npiregistry.cms.hhs.gov/api-page  (public, no key)
"""

import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import requests

API = "https://npiregistry.cms.hhs.gov/api/"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
PAGE = 200
MAX_SKIP = 1000  # the API refuses to page further than this
# Every 3-digit ZIP prefix used in New York State.
ZIP3 = ["005", "063"] + [str(z) for z in range(100, 150)]
FIELDS = [
    "npi", "name", "other_names", "taxonomies", "last_updated", "enumerated",
    "loc_street", "loc_city", "loc_state", "loc_zip",
    "mail_city", "mail_state", "mail_zip",
]


def get(params: dict) -> dict:
    for attempt in range(4):
        try:
            r = requests.get(API, params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def fetch_zip3(prefix: str) -> list[dict]:
    rows, skip = [], 0
    while True:
        body = get({
            "version": "2.1", "enumeration_type": "NPI-2", "state": "NY",
            "taxonomy_description": "Ambulance", "postal_code": f"{prefix}*",
            "limit": PAGE, "skip": skip,
        })
        if "Errors" in body:
            raise RuntimeError(f"{prefix}: {body['Errors']}")
        got = body.get("results", [])
        rows += got
        if len(got) < PAGE:
            return rows
        skip += PAGE
        if skip > MAX_SKIP:
            print(f"warning: ZIP {prefix} has more rows than the API will page",
                  file=sys.stderr)
            return rows


def flatten(r: dict) -> dict:
    by = {a["address_purpose"]: a for a in r.get("addresses", [])}
    loc, mail = by.get("LOCATION", {}), by.get("MAILING", {})
    basic = r["basic"]
    return {
        "npi": r["number"],
        "name": basic.get("organization_name", ""),
        "other_names": " | ".join(
            o.get("organization_name", "") for o in r.get("other_names", [])),
        "taxonomies": " | ".join(sorted({t["desc"] or "" for t in r["taxonomies"]})),
        "last_updated": basic.get("last_updated", ""),
        "enumerated": basic.get("enumeration_date", ""),
        "loc_street": loc.get("address_1", ""),
        "loc_city": loc.get("city", ""), "loc_state": loc.get("state", ""),
        "loc_zip": loc.get("postal_code", "")[:5],
        "mail_city": mail.get("city", ""),
        "mail_state": mail.get("state", ""), "mail_zip": mail.get("postal_code", "")[:5],
    }


def main() -> None:
    with ThreadPoolExecutor(4) as pool:
        batches = list(pool.map(fetch_zip3, ZIP3))
    # One NPI can match two prefixes (location in one, mailing in the other).
    rows = {r["number"]: flatten(r) for batch in batches for r in batch}
    out = RAW / f"nppes_ny_ambulance_{date.today().isoformat()}.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows[k] for k in sorted(rows))
    print(f"{len(rows)} organisations -> {out}")


if __name__ == "__main__":
    main()
