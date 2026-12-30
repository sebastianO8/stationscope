"""
Open every web page cited in the station research and check that the address
really appears on it.

The research (data/raw/station_research_<date>.json) was done by AI agents with
web search. An agent can misread a page or invent a link, so nothing it wrote is
trusted until a plain program has fetched the page and found the house number
next to the street name. The result is one of:
  found      number and street name appear together on the page
  not_found  the page opened but the address is not on it
  unreadable the page refused us, timed out or is an image/scan

Output: data/processed/research_link_checks.csv
"""

import csv
import html
import io
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pdfplumber
import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "processed" / "research_link_checks.csv"
FIELDS = ["agency_code", "street", "city", "source_url", "result", "checked"]
HEADERS = {"User-Agent": "ems-access-research/1.0 (checks cited addresses)"}
SKIP = {"n", "s", "e", "w", "north", "south", "east", "west", "old", "the", "st", "saint",
        "state", "county", "us", "ny", "nys", "new", "york", "route", "rt", "rte", "cr", "co",
        "highway", "hwy", "road", "rd", "street", "avenue", "ave"}
MAX_PDF_PAGES = 120


def page_text(url: str) -> str | None:
    try:
        r = requests.get(url, headers=HEADERS, timeout=25)
        if r.status_code != 200:
            return None
        if "pdf" in r.headers.get("content-type", "") or url.lower().endswith(".pdf"):
            with pdfplumber.open(io.BytesIO(r.content)) as pdf:
                return " ".join((p.extract_text() or "") for p in pdf.pages[:MAX_PDF_PAGES])
        text = re.sub(r"<(script|style)\b.*?</\1>", " ", r.text, flags=re.S | re.I)
        return html.unescape(re.sub(r"<[^>]+>", " ", text) + " " + r.text)
    except Exception:  # a page that cannot be read is a result, not a crash
        return None


def address_on_page(street: str, text: str) -> bool:
    """House number followed closely by the street's distinctive word or number."""
    words = re.findall(r"[a-z0-9]+", street.lower())
    if not words or not words[0][0].isdigit():
        return False
    number, rest = words[0], words[1:]
    keys = [w for w in rest if w not in SKIP] or rest
    body = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
    return any(re.search(rf"\b{re.escape(number)}\b.{{0,40}}\b{re.escape(k)}", body) for k in keys)


def main() -> None:
    research = json.load(open(sorted((ROOT / "data" / "raw").glob("station_research_*.json"))[-1]))
    claims = []
    for r in research:
        sites = [r] + r.get("other_stations", [])
        claims += [(r["code"], s["street"], s.get("city", ""), s["source_url"])
                   for s in sites if s.get("street") and s.get("source_url")]
    # Pages already confirmed are not fetched again; everything else is retried.
    done = {}
    if OUT.exists():
        with open(OUT, newline="") as f:
            done = {(r["agency_code"], r["street"], r["source_url"]): r
                    for r in csv.DictReader(f) if r["result"] == "found"}
    kept = [done[k] for c in claims if (k := (c[0], c[1], c[3])) in done]
    claims = [c for c in claims if (c[0], c[1], c[3]) not in done]
    urls = sorted({c[3] for c in claims})
    with ThreadPoolExecutor(12) as pool:
        pages = dict(zip(urls, pool.map(page_text, urls)))
    rows = [dict(zip(FIELDS, (code, street, city, url,
                              "unreadable" if not pages[url] or len(pages[url]) < 200
                              else "found" if address_on_page(street, pages[url]) else "not_found",
                              date.today().isoformat())))
            for code, street, city, url in claims]
    rows = sorted(kept + rows, key=lambda r: (r["agency_code"], r["street"]))
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    for k in ("found", "not_found", "unreadable"):
        print(f"{k:11}{sum(r['result'] == k for r in rows):5}")


if __name__ == "__main__":
    sys.exit(main())
