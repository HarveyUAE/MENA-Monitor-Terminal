"""Refresh weekly Drewry WCI spot rates, preserving the last complete assessment."""
import html
import re
from datetime import datetime, timedelta, timezone

from event_monitor import ROOT, load_json, write_json
from fetch_feeds import fetch

OUTPUT = ROOT / "data/shipping.json"
SOURCE = "https://www.drewry.co.uk/supply-chain-advisors/supply-chain-expertise/world-container-index-assessed-by-drewry"
# Last Thursday assessment before 28 February. Drewry overwrites its weekly page.
ARCHIVE = "https://www.hellenicshippingnews.com/drewry-world-container-index-down-1-last-week-8/"
BASE = {
    "genoa": ("Shanghai → Genoa", 2826),
    "rotterdam": ("Shanghai → Rotterdam", 2094),
    "global": ("World Container Index", 1899),
}
PRICE = re.compile(r"\$\s*(\d{1,2},\d{3}|\d{3,5})(?![\d.,]\d|\d)")
PORT = re.compile(r"Shanghai(?:\s+to\s+|\s*[–—-]\s*)(Genoa|Rotterdam)\b", re.I)


def parse(page, today):
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())
    header = re.search(r"detailed assessment for \w+, (\d{1,2} [A-Za-z]+ 20\d\d)", text, re.I)
    if not header:
        raise ValueError("Missing assessment date")
    day, month, year = header[1].split()
    stamp = datetime.strptime(f"{day} {month[:3]} {year}", "%d %b %Y").date()
    if not today - timedelta(days=14) <= stamp <= today:
        raise ValueError("Expired or future assessment")
    article = text[header.end():].split("Spot freight rates by major route")[0]
    composite = re.search(r"World Container Index \(WCI\)[^.$]{0,180}" + PRICE.pattern +
                          r" per 40[ -]?ft container", article, re.I)
    if not composite:
        raise ValueError("Missing global 40ft quote")
    prices = {"global": int(composite[1].replace(",", ""))}
    # The commentary can list both routes then both prices, or interleave them.
    for sentence in re.split(r"\.\s+", article):
        ports = [p.lower() for p in PORT.findall(sentence)]
        if not ports:
            continue
        quotes = PRICE.findall(sentence)
        if len(ports) != len(quotes) or not re.search(r"40[ -]?ft", sentence, re.I):
            raise ValueError("Ambiguous route quotes")
        for port, quote in zip(ports, quotes):
            if port in prices:
                raise ValueError("Duplicate route")
            prices[port] = int(quote.replace(",", ""))
        if prices.keys() == BASE.keys():
            return stamp.isoformat(), prices
    raise ValueError("Missing route")


def collect(previous, today):
    try:
        stamp, prices = parse(fetch(SOURCE, timeout=20).decode("utf-8"), today)
        if any(stamp < row["asOf"] for row in previous):
            raise ValueError("Assessment moved backwards")
    except (OSError, ValueError) as error:
        print(f"::warning::Drewry WCI retained: {error}")
        return [{**row, "status": "retained"} for row in previous]
    return [
        {"id": key, "title": title, "unit": "USD/40ft", "source": "Drewry WCI",
         "sourceUrl": SOURCE, "asOf": stamp, "price": prices[key], "status": "ok",
         "baseDate": "2026-02-26", "basePrice": base, "baseSourceUrl": ARCHIVE,
         "changePct": round((prices[key] / base - 1) * 100, 1)}
        for key, (title, base) in BASE.items()
    ]


def main():
    rates = collect(load_json(OUTPUT).get("rates", []), datetime.now(timezone.utc).date())
    if rates:
        write_json(OUTPUT, {"rates": rates})


if __name__ == "__main__":
    main()
