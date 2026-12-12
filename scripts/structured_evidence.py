"""Read registered public primary records into a review packet, keeping only structured fields."""
import argparse
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from safe_http import fetch_bytes

REGISTRY = Path(__file__).resolve().parents[1] / "data" / "evidence-sources.json"
HOUSE = "https://clerk.house.gov"


def house_vote(record, retrieve=fetch_bytes):
    year, number = record.get("year"), record.get("number")
    if type(year) is not int or not 1990 <= year <= datetime.now().year or type(number) is not int or not 1 <= number <= 999:
        raise ValueError("Invalid registered roll call")
    url = f"{HOUSE}/evs/{year}/roll{number:03d}.xml"
    raw = retrieve(url, timeout=8, max_bytes=512_000, max_decoded=512_000)
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", raw, re.I):
        raise ValueError("Cannot use a roll call containing document type or entity declarations")
    doc = ElementTree.fromstring(raw).find("vote-metadata")
    if doc is None or doc.findtext("rollcall-num") != str(number) or doc.findtext("chamber") != "U.S. House of Representatives":
        raise ValueError("Unexpected roll call identity")
    action = doc.find("action-time")
    date = datetime.strptime(doc.findtext("action-date", ""), "%d-%b-%Y")
    if date.year != year or action is None:
        raise ValueError("Unexpected action date")
    clock = datetime.strptime(action.get("time-etz", ""), "%H:%M").time()
    at = datetime.combine(date, clock, ZoneInfo("America/New_York")).isoformat()
    totals = {key: int(doc.findtext(f"vote-totals/totals-by-vote/{key}-total", "-1"))
              for key in ("yea", "nay", "present", "not-voting")}
    if not 1 <= sum(totals.values()) <= 435 or min(totals.values()) < 0:
        raise ValueError("Invalid roll-call totals")
    return {
        "id": f"us-house-{year}-{number}", "url": f"{HOUSE}/Votes/{year}{number}",
        "publisher": "U.S. House Clerk", "language": "en", "access": "public-record", "scope": "U.S. House",
        "stage": "vote", "actionAt": at, "measure": doc.findtext("legis-num"), "question": doc.findtext("vote-question"),
        "result": doc.findtext("vote-result"), "totals": totals, "contentHash": hashlib.sha256(raw).hexdigest(),
    }


def catalogue(registry=REGISTRY, retrieve=fetch_bytes):
    data = json.loads(registry.read_text())
    if data.get("version") != 1:
        raise ValueError("Unsupported evidence source registry")
    records, failures = [], []
    for entry in data.get("structuredRecords", [])[:10]:
        if entry.get("type") == "house-roll-call":
            try:
                records.append(house_vote(entry, retrieve))
            except (OSError, ValueError, ElementTree.ParseError) as exc:
                failures.append({"source": f"house:{entry.get('year')}:{entry.get('number')}", "reason": type(exc).__name__})
    return {"records": records, "failures": failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    args = parser.parse_args()
    print(json.dumps(catalogue(args.registry), indent=2))
