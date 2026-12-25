"""Ships on the US or UK sanctions list seen around Hormuz: crossing it, loading at Fujairah, passing oil at sea, or in the area now.

The idea is World Monitor's (scripts/seed-hormuz-monitor.mjs), which screens the same tracker against its own copy of the official
lists. It also accepts a ship whose name alone matches. Names are reused: two ships called Nanda Devi are not the same hull. Here only a
number counts. The hull's IMO number stays with it for life. Its radio number (MMSI) changes with the flag and can be faked, so
such a match is worded as what it is: the ship broadcasts the number on the listing.

  - Our own matches: the numbers the tracker gives (CC BY 4.0) against the official lists, as read by scripts/official_records.mjs
    (data/listed-vessels.json).
  - The tracker's matches of crossings, which it makes on IMO numbers that it does not publish. Each is shown only when it can be tied
    to one official entry. They derive from OpenSanctions (CC BY-NC 4.0, so NON-COMMERCIAL use only, with credit). Set
    USE_TRACKER_MATCHES to False if this site is ever sold, carries advertising or is used inside a business.

Writes data/listed-ships.json. A ship that cannot be checked is counted as such, never as clear.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from atomic_io import write_json
from refresh_portwatch import CROSSINGS_PAGE, plain
from refresh_signals import read

DATA = Path(__file__).resolve().parents[1] / "data"
USE_TRACKER_MATCHES = True
DAYS = 7
MATCHES_URL = CROSSINGS_PAGE + f"api/sanctioned_vessels/list?hours={24 * DAYS}"
CROSSED_URL = CROSSINGS_PAGE + f"api/crossings?hours={24 * DAYS}&limit=1000"
SHIPS_URL = CROSSINGS_PAGE + "api/ships?limit=5000"
BYPASS_URL = CROSSINGS_PAGE + "api/bypass?hours=168"
NEEDED = {"SDN": "US", "uk-fcdo": "UK"}   # without either list a ship cannot be called unlisted. The UN list marks no entry as a ship
MAX_AGE = timedelta(hours=6)     # an older poll is not "this week"
AREA_SHOWN = 120


def moment(value):
    at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def stamp(at):
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def key(name):
    return re.sub(r"[^a-z0-9]+", " ", str(name or "").casefold()).strip()


def valid_imo(value):
    """The number when its check digit holds, else "". The seventh digit is the last digit of 7a+6b+5c+4d+3e+2f."""
    digits = str(value or "")
    if not re.fullmatch(r"\d{7}", digits):
        return ""
    return digits if sum(int(d) * w for d, w in zip(digits, range(7, 1, -1))) % 10 == int(digits[6]) else ""


class Lists:
    """The ships on the official lists, by IMO number, radio number, name and entry."""
    def __init__(self, doc):
        lists = doc.get("lists") or {}
        lacking = [name for key_, name in NEEDED.items() if not (lists.get(key_) or {}).get("ships")]
        if doc.get("version") != 1 or lacking:
            raise ValueError(f"no ships read from the {' and '.join(lacking) or 'official'} list")
        self.about, self.by_imo, self.by_mmsi, self.by_name, self.by_id = {k: v for k, v in lists.items() if v["ships"]}, {}, {}, {}, {}
        for ship in doc["ships"]:
            self.by_id[ship["id"]] = ship
            for imo in ship["imo"]:
                self.by_imo.setdefault(imo, []).append(ship)
            for number in ship.get("mmsi") or []:
                self.by_mmsi.setdefault(number, []).append(ship)
            for name in {key(n) for n in (ship["name"], *ship["aka"])}:
                self.by_name.setdefault(name, []).append(ship)

    def with_imo(self, imo):
        return self.by_imo.get(valid_imo(imo), [])

    def with_mmsi(self, number):
        return self.one_hull(self.by_mmsi.get(str(number or ""), []))

    def one_hull(self, ships):
        """These entries, with the same hull's on the other list, when they are about one hull with an IMO number. Otherwise nothing."""
        if not ships or len({tuple(s["imo"]) for s in ships}) != 1 or not ships[0]["imo"]:
            return []
        return list({s["id"]: s for s in [*ships, *(o for imo in ships[0]["imo"] for o in self.by_imo[imo])]}.values())

    def entry(self, match):
        """The official entries behind one of the tracker's matches: by OFAC's own entry number, by an IMO number in the listed name, or
        by the listed name when it is listed on the same day."""
        number = re.fullmatch(r"ofac-(\d+)", str(match.get("entity_id") or ""))
        ship = self.by_id.get(f"SDN:{number[1]}") if number else None
        if ship:
            return self.one_hull([ship])
        named = re.search(r"\bIMO (\d{7})\b", str(match.get("listed_name") or ""))
        if named:
            return self.with_imo(named[1])
        return self.one_hull([s for s in self.by_name.get(key(match.get("listed_name")), []) if s["listed"] == str(match.get("listing_date"))[:10]])

    def shown(self, ships):
        return [dict(id=s["id"], by=self.about[s["list"]]["by"], name=s["name"], programs=s["programs"], since=s["listed"])
                for s in sorted(ships, key=lambda s: (list(self.about).index(s["list"]), s["listed"]))]


def described(ship, lists, basis, found):
    return dict(name=plain(ship.get("ship_name") or ship.get("name"), 40) or "Name not given", flag=plain(ship.get("ship_flag") or ship.get("flag"), 2),
                type=plain(ship.get("ship_category"), 40), **({"basis": basis, "lists": lists.shown(found)} if found else {}))


def in_week(at, now):
    return timedelta(0) <= now - at <= timedelta(days=DAYS)


class Numbers:
    """Each ship's IMO and radio number, by the tracker's ship number. A ship given two different ones has none, and a listed radio
    number that two ships broadcast says nothing about either."""
    def __init__(self, lists, bypass=None, ships=(), crossed=(), known=None):
        self.lists, self.imo, self.mmsi, users = lists, dict(known or {}), {}, {}
        self.disputed = set()   # ships that two sources tie to different listings
        for transfer in ((bypass or {}).get("sts") or {}).get("transfers") or []:
            for ship in (transfer.get("big"), transfer.get("small")):
                if ship and ship.get("mmsi") and valid_imo(ship.get("imo")):
                    self.keep(self.imo, ship["mmsi"], valid_imo(ship["imo"]))
        for ship in (*ships, *crossed):
            if isinstance(ship, dict) and ship.get("mmsi") and re.fullmatch(r"\d{9}", str(ship.get("ais_mmsi") or "")):
                self.keep(self.mmsi, ship["mmsi"], str(ship["ais_mmsi"]))
                users.setdefault(str(ship["ais_mmsi"]), {})[str(ship["mmsi"])] = plain(ship.get("ship_name") or ship.get("name"), 40)
        self.shared = {ship: name for number, by in users.items() if len(by) > 1 and lists.with_mmsi(number) for ship, name in by.items()}

    @staticmethod
    def keep(numbers, ship, number):
        numbers[str(ship)] = number if numbers.get(str(ship), number) == number else ""

    def side(self, ship):
        """(row, whether it could be checked). A hull's own number decides before the radio number."""
        ship = ship or {}
        known = str(ship.get("mmsi"))
        if known in self.disputed:
            return described(ship, self.lists, "", []), False
        imo = valid_imo(ship.get("imo")) or self.imo.get(known, "")
        if imo:
            return dict(described(ship, self.lists, "imo", self.lists.with_imo(imo)), imo=imo), True
        radio = "" if known in self.shared else self.mmsi.get(known, "")
        return described(ship, self.lists, "mmsi", self.lists.with_mmsi(radio)), bool(radio)


def crossings(rows, numbers, now):
    """{tracker's ship number: row} for the listed ships that crossed, and how many ships were checked or could not be."""
    out, known, unknown = {}, set(), set()
    for crossing in rows:
        try:
            at, ship = moment(crossing["detected_at"]), str(crossing["mmsi"])
            if not in_week(at, now):
                continue
            row, could = numbers.side(crossing)
            (known if could else unknown).add(ship)
            add(out, ship, row, at, crossing["direction"])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    if not known:
        raise ValueError("no ship crossed in a week")
    return out, dict(checked=len(known), unchecked=len(unknown - known))


def add(out, ship, row, at, direction):
    """One row for each ship, with its latest crossing."""
    if "lists" not in row:
        return
    kept = out.setdefault(ship, dict(row, at="", direction=""))
    if stamp(at) > kept["at"]:
        kept.update(at=stamp(at), direction={"inbound": "in", "outbound": "out"}.get(direction, ""))


def tracker_matches(payload, numbers, now, out):
    """Add the tracker's own number matches to `out`. One that disagrees with our own check takes both down. Returns what was left out, and the day its listings run to."""
    listings = moment(payload["last_refreshed"])   # its copy of the lists, not its last look at the ships
    if not timedelta(minutes=-10) <= now - listings <= timedelta(days=30):
        raise ValueError("old listings")
    lists, names, untied, unread = numbers.lists, set(), dict(numbers.shared), 0
    for match in payload["matches"]:
        try:
            at, ship, basis = moment(match["detected_at"]), str(match["mmsi"]), match["confidence"]
            if not in_week(at, now):
                continue
            if basis not in ("imo", "mmsi"):
                names.add(ship)
                continue
            row = described(match, lists, f"tracker-{basis}", lists.entry(match))
            found = {x["id"] for x in row.get("lists") or []}
            ours = {x["id"] for x in out[ship]["lists"]} if ship in out else {x["id"] for x in lists.with_imo(numbers.imo.get(ship))}
            if not found:   # it ties to no entry here, which says nothing against a match of our own
                if ship not in out:
                    untied[ship] = row["name"]
                continue
            if ship in numbers.shared or (ship in out or numbers.imo.get(ship)) and not found & ours:
                untied[ship] = row["name"]
                numbers.disputed.add(ship)   # for the other parts too
                out.pop(ship, None)
                continue
            if ship in untied:
                continue
            if ship in out and out[ship]["basis"] == "mmsi":   # both agree, and the tracker may have had the hull's number
                out[ship]["basis"] = f"tracker-{basis}"
            add(out, ship, row, at, match["direction"])
        except (KeyError, TypeError, ValueError, AttributeError):
            unread += 1
    return dict(listingsTo=listings.date().isoformat(), nameOnly=len(names - set(out)), untied=sorted({n for n in untied.values() if n})[:12], unread=unread)


def at_sea(payload, numbers, now):
    """The week's transfers and loadings with a listed ship, and how many ships could be checked."""
    if not timedelta(minutes=-10) <= now - moment(payload["generated"]) <= MAX_AGE:
        raise ValueError("old transfers")
    parts = []
    week = lambda value: value and in_week(min(moment(value), now), now)
    transfers = [(t["start"], [t.get("big"), t.get("small")], dict(area=plain(t.get("area"), 40))) for t in payload["sts"]["transfers"] if week(t["end"])]
    loadings = [(c["left"], [c], {}) for c in payload["calls"] if c["status"] == "counted" and week(c["left"])]
    for group in (transfers, loadings):
        rows, known, unknown = [], set(), set()
        for at, both, more in group:
            sides = [numbers.side(s) for s in both]
            for ship, (row, could) in zip(both, sides):
                (known if could else unknown).add(str((ship or {}).get("mmsi") or row["name"]))
            if any("lists" in row for row, _ in sides):
                rows.append(dict(at=stamp(moment(at)), **more, ships=[row for row, _ in sides]))
        parts.append(dict(rows=rows, checked=len(known), unchecked=len(unknown - known)))
    return parts


def in_area(ships, numbers, now):
    """Listed ships at the latest poll."""
    def seen(ship):
        try:
            return moment(ship["timestamp"])
        except (KeyError, TypeError, ValueError):
            return None
    timed = [(s, at) for s in ships if (at := seen(s))]
    polled = max(at for _, at in timed)
    if not timedelta(minutes=-10) <= now - polled <= MAX_AGE:
        raise ValueError("old positions")
    zones = {"persian_gulf": "The Gulf", "gulf_of_oman": "Gulf of Oman", "strait": "Strait of Hormuz"}
    sides = [(s, at, *numbers.side(s)) for s, at in timed if polled - at <= timedelta(hours=12) and s.get("zone") in zones]
    rows = [dict(row, at=stamp(at), area=zones[s["zone"]]) for s, at, row, _ in sides if "lists" in row]
    rows.sort(key=lambda r: (["Strait of Hormuz", "Gulf of Oman", "The Gulf"].index(r["area"]), r["name"]))
    could = sum(c for *_, c in sides)
    return dict(rows=rows[:AREA_SHOWN], total=len(rows), checked=could, unchecked=len(sides) - could)


def carried(part, lists, now):
    """A part from an earlier run, without what has aged out or has since left the lists."""
    def still(row):
        kept = [x for x in row.get("lists") or [] if x.get("id") in lists.by_id]
        return {**{k: v for k, v in row.items() if k != "lists"}, **({"lists": kept} if kept else {})}
    rows = []
    for row in part.get("rows") or []:
        if not in_week(min(moment(row["at"]), now), now):
            continue
        row = dict(row, ships=[still(s) for s in row["ships"]]) if "ships" in row else still(row)
        if any("lists" in s for s in row.get("ships", [row])):
            rows.append(row)
    return dict(part, rows=rows, ok=False, **({"total": len(rows)} if "total" in part else {}))


def update(previous, doc, now, fetch=read):
    """The next file. A part that cannot be read keeps its last answer and says when that was."""
    lists = Lists(doc)
    out = dict(version=2, generatedAt=stamp(now), days=DAYS, source=CROSSINGS_PAGE,
               listsRead=[dict(by=a["by"], url=a["url"], publishedAt=a["publishedAt"], readOn=a["readOn"]) for a in lists.about.values()])
    pages = {}

    def page(url):
        if url not in pages:
            pages[url] = json.loads(fetch(url))
        return pages[url]

    def optional(url):   # helps the others, which go on without it
        try:
            return page(url)
        except Exception:
            return {}
    ships = optional(SHIPS_URL)
    ships = ships if isinstance(ships, list) else ships.get("ships") or []
    crossed_rows = optional(CROSSED_URL)
    bypass = optional(BYPASS_URL)
    numbers = Numbers(lists, bypass, ships, crossed_rows if isinstance(crossed_rows, list) else (),
                      known=None if bypass else previous.get("imo"))
    if numbers.imo:
        out["imo"] = numbers.imo   # so that a ship its IMO number clears stays cleared while the transfers cannot be read

    def part(name, make):
        try:
            out[name] = dict(make(), ok=True, checkedAt=stamp(now))
        except Exception as error:   # a source's bad answer must not lose the other parts
            print(f"::warning title=Listed ships::{name} not read: {type(error).__name__}: {str(error)[:160]}")
            if isinstance(previous.get(name), dict) and previous.get("version") == 2:
                out[name] = carried(previous[name], lists, now)

    def crossed():
        rows, counts = crossings(page(CROSSED_URL), numbers, now)
        tracker = {}
        if USE_TRACKER_MATCHES:
            try:
                tracker = dict(tracker=tracker_matches(page(MATCHES_URL), numbers, now, rows))
            except Exception as error:
                print(f"::warning title=Listed ships::tracker's matches not read: {type(error).__name__}: {str(error)[:160]}")
                tracker = dict(tracker=None)
        return dict(rows=sorted(rows.values(), key=lambda r: r["at"], reverse=True), **counts, **tracker)

    part("crossings", crossed)
    part("transfers", lambda: at_sea(page(BYPASS_URL), numbers, now)[0])
    part("loadings", lambda: at_sea(page(BYPASS_URL), numbers, now)[1])
    part("area", lambda: in_area(ships, numbers, now))
    return out


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main(folder=DATA):
    folder = Path(folder)
    try:
        out = update(load(folder / "listed-ships.json"), load(folder / "listed-vessels.json"), datetime.now(timezone.utc))
    except ValueError as error:
        print(f"::warning title=Listed ships::nothing checked: {error}")
        return 0
    write_json(folder / "listed-ships.json", out)
    print("Listed ships: " + ", ".join(f"{len(out[p]['rows'])} {p}" for p in ("crossings", "transfers", "loadings", "area") if p in out))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
