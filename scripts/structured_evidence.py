"""Read registered public primary records into a review packet, keeping only structured fields."""
import argparse
import hashlib
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from safe_http import fetch_bytes

REGISTRY = Path(__file__).resolve().parents[1] / "data" / "evidence-sources.json"
HOUSE = "https://clerk.house.gov"
OMAN = "https://www.fm.gov.om"
UKMTO = "https://www.ukmto.org"
SITUATION = REGISTRY.with_name("situation.json")
UKMTO_ID = re.compile(r"ukmto:([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")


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


class OmanTranslationLink(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_attribution = False
        self.links = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "p":
            self.in_attribution = "ar-translation-link" in (attributes.get("class") or "").split()
        if tag == "a" and self.in_attribution and attributes.get("href"):
            self.links.append(attributes["href"])

    def handle_endtag(self, tag):
        if tag == "p":
            self.in_attribution = False


def oman_pair(entry, retrieve=fetch_bytes):
    english, arabic = (entry.get(key) for key in ("english", "arabic"))
    if not all(type(value) is int and 1 <= value <= 9999999 for value in (english, arabic)):
        raise ValueError("Invalid Oman ministry publication IDs")
    translated = f"{OMAN}/en/{english}/"
    original = f"{OMAN}/ar/{arabic}/"
    raw = retrieve(translated, timeout=8, max_bytes=1_500_000, max_decoded=1_500_000)
    parser = OmanTranslationLink()
    parser.feed(raw.decode("utf-8"))
    if {urljoin(translated, link) for link in parser.links} != {original}:
        raise ValueError("Ministry translation attribution does not identify the registered original")
    return {
        "id": f"oman-mfa-ar-{arabic}", "url": original, "publisher": "Oman Foreign Ministry",
        "language": "ar", "access": "public-record",
        "translations": [{"url": translated, "language": "en", "status": "unofficial-publisher-translation"}],
        "origin": "Oman Foreign Ministry",
        "reviewInstruction": "Check the original Arabic for scope, numbers, dates and official status.",
    }


def ukmto_notices(snapshot):
    records = {}
    for event in snapshot.get("events", []):
        for report in event.get("reports", []):
            if report.get("source") != "ukmto" or report.get("kind") != "official":
                continue
            identity = UKMTO_ID.fullmatch(report.get("recordId") or "")
            number = report.get("notice") or ""
            if not identity or not re.fullmatch(r"ukmto:[0-9]{1,4}:20[0-9]{2}", number):
                continue
            urls = [f"{UKMTO}/recent-incidents#{identity[1]}", f"{UKMTO}/#{identity[1]}"]
            if report.get("url") not in urls:
                continue
            facts = report.get("noticeFacts") or {}
            actual = {key: report.get(key) for key in ("notice", "publishedAt", "eventAt")}
            actual["noticeFacts"] = facts
            records[identity[0]] = {
                "id": identity[0], "url": report["url"], "aliases": urls, "notice": number,
                "publishedAt": report.get("publishedAt"), "eventAt": report.get("eventAt"),
                "publisher": "UKMTO", "language": "en", "access": "public-record",
                "noticeType": facts.get("type"), "location": facts.get("place"),
                "contentHash": hashlib.sha256(json.dumps(actual, sort_keys=True).encode()).hexdigest(),
            }
    return sorted(records.values(), key=lambda row: (row["publishedAt"] or "", row["id"]), reverse=True)[:20]


def catalogue(registry=REGISTRY, retrieve=fetch_bytes, situation=SITUATION):
    data = json.loads(registry.read_text())
    if data.get("version") != 1:
        raise ValueError("Unsupported evidence source registry")
    records, failures = [], []
    for entry in data.get("structuredRecords", [])[:10]:
        kind = entry.get("type")
        try:
            if kind == "house-roll-call":
                records.append(house_vote(entry, retrieve))
            elif kind == "oman-ministry-pair":
                records.append(oman_pair(entry, retrieve))
            elif kind == "ukmto-situation":
                records.extend(ukmto_notices(json.loads(situation.read_text())))
        except (OSError, ValueError, ElementTree.ParseError) as exc:
            failures.append({"source": kind, "entry": entry, "reason": type(exc).__name__})
    return {"records": records, "failures": failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--situation", type=Path, default=SITUATION)
    args = parser.parse_args()
    print(json.dumps(catalogue(args.registry, situation=args.situation), indent=2))
