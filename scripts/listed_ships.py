"""Ships on a sanctions list that crossed Hormuz, loaded at Fujairah or passed oil at sea in the Gulf of Oman this week.

The idea is World Monitor's (scripts/seed-hormuz-monitor.mjs), which screens the same tracker against its own copy of the
official lists. It also accepts a ship whose name alone matches. Names are reused: that way India's state gas carrier Nanda Devi
is taken for a listed ship. Here only a number counts, the hull's IMO number or its radio number (MMSI).

  - Crossings: the tracker publishes its own number matches. Each must also be found on the official US, UK or UN list as read by
    scripts/official_records.mjs (data/listed-vessels.json). Its match data derives from OpenSanctions (CC BY-NC 4.0, so
    NON-COMMERCIAL use only, with credit). Set USE_TRACKER_MATCHES to False if this site is ever sold or carries advertising.
  - Transfers at sea and loadings: the tracker gives an IMO number for most ships, which is compared with the lists here.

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
BYPASS_URL = CROSSINGS_PAGE + "api/bypass?hours=168"
BASIS = {"imo": "IMO number", "mmsi": "radio number (MMSI)"}
MAX_AGE = timedelta(hours=6)     # an older poll is not "this week"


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
    """The ships on the official lists, by IMO number, by name and by entry."""
    def __init__(self, doc):
        if doc.get("version") != 1 or not doc.get("ships"):
            raise ValueError("no list of ships")
        self.about, self.by_imo, self.by_name, self.by_id = doc["lists"], {}, {}, {}
        for ship in doc["ships"]:
            self.by_id[ship["id"]] = ship
            for imo in ship["imo"]:
                self.by_imo.setdefault(imo, []).append(ship)
            for name in {key(n) for n in (ship["name"], *ship["aka"])}:
                self.by_name.setdefault(name, []).append(ship)

    def with_imo(self, imo):
        return self.by_imo.get(valid_imo(imo), [])

    def entry(self, match):
        """The official entries behind one of the tracker's matches: by OFAC's own entry number, by an IMO number in the listed name, or
        by the listed name when it is listed on the same day. A name shared by two hulls on that day proves nothing."""
        number = re.fullmatch(r"ofac-(\d+)", str(match.get("entity_id") or ""))
        ship = self.by_id.get(f"SDN:{number[1]}") if number else None
        if ship:
            return self.siblings([ship])
        named = re.search(r"\bIMO (\d{7})\b", str(match.get("listed_name") or ""))
        if named:
            return self.with_imo(named[1])
        found = [s for s in self.by_name.get(key(match.get("listed_name")), []) if s["listed"] == str(match.get("listing_date"))[:10]]
        hulls = {tuple(s["imo"]) for s in found}
        return self.siblings(found) if len(hulls) == 1 else []

    def siblings(self, ships):
        """The same hull on the other lists."""
        out = {s["id"]: s for s in ships}
        for ship in ships:
            for imo in ship["imo"]:
                out.update({s["id"]: s for s in self.by_imo[imo]})
        return list(out.values())

    def shown(self, ships):
        return [dict(by=self.about[s["list"]]["by"], name=s["name"], programs=s["programs"], since=s["listed"])
                for s in sorted(ships, key=lambda s: (list(self.about).index(s["list"]), s["listed"]))]


def crossings(payload, lists, now):
    """One row for each ship, with its latest crossing. Returns (rows, how many of the tracker's matches rest on a name alone or are not
    on the lists read here)."""
    if not timedelta(minutes=-10) <= now - moment(payload["last_refreshed"]) <= timedelta(days=4):
        raise ValueError("old sanctions matches")
    rows, names, missing = {}, set(), set()
    for match in payload["matches"]:
        at, ship = moment(match["detected_at"]), str(match["mmsi"])
        if not timedelta(0) <= now - at <= timedelta(days=DAYS) + MAX_AGE:
            continue
        if match["confidence"] not in BASIS:
            names.add(ship)
            continue
        found = lists.entry(match)
        if not found:
            missing.add(ship)
            continue
        row = rows.setdefault(ship, dict(name=plain(match["ship_name"], 40) or "Name not given", flag=plain(match.get("ship_flag") or match["flag"], 2),
                                         type=plain(match.get("ship_category"), 40), basis=BASIS[match["confidence"]], at="", direction="",
                                         lists=lists.shown(found)))
        if stamp(at) > row["at"]:
            row.update(at=stamp(at), direction={"inbound": "in", "outbound": "out"}.get(match["direction"], ""))
    return sorted(rows.values(), key=lambda r: r["at"], reverse=True), dict(nameOnly=len(names - set(rows)), notOnLists=len(missing - set(rows)))


def side(ship, lists):
    imo = valid_imo((ship or {}).get("imo"))
    found = lists.with_imo(imo)
    return dict(name=plain((ship or {}).get("name"), 40) or "Name not given", flag=plain((ship or {}).get("flag"), 2),
                **({"imo": imo} if imo else {}), **({"lists": lists.shown(found)} if found else {}))


def at_sea(payload, lists, now):
    """Transfers of the week with a listed ship on either side, and how many ships could be checked."""
    if not timedelta(minutes=-10) <= now - moment(payload["generated"]) <= MAX_AGE:
        raise ValueError("old transfers")
    since, rows, checked, unknown = now - timedelta(days=DAYS), [], set(), set()
    numbers = {}
    for transfer in payload["sts"]["transfers"]:
        ships = [transfer.get("big"), transfer.get("small")]
        numbers.update({str(s["mmsi"]): valid_imo(s.get("imo")) for s in ships if s and s.get("mmsi") and valid_imo(s.get("imo"))})
        if moment(transfer["end"]) < since:
            continue
        pair = [side(s, lists) for s in ships]
        for s, shown in zip(ships, pair):
            (checked if "imo" in shown else unknown).add(str((s or {}).get("mmsi") or shown["name"]))
        if any("lists" in s for s in pair):
            rows.append(dict(at=stamp(moment(transfer["start"])), open=transfer.get("open") is True, area=plain(transfer.get("area"), 40), ships=pair))
    transfers = dict(rows=rows, checked=len(checked), unchecked=len(unknown - checked))
    # Loadings carry no IMO number. The tracker's own ship number leads to one when the ship also took part in a transfer.
    loaded, seen, blind = [], set(), set()
    for call in payload["calls"]:
        if call["status"] != "counted" or not call["left"] or not since <= moment(call["left"]) <= now:
            continue
        ship = side(dict(call, imo=numbers.get(str(call["mmsi"]))), lists)
        (seen if "imo" in ship else blind).add(str(call["mmsi"]))
        if "lists" in ship:
            loaded.append(dict(at=stamp(moment(call["left"])), ships=[ship]))
    return transfers, dict(rows=loaded, checked=len(seen), unchecked=len(blind))


def update(previous, doc, now, fetch=read):
    """The next file. A part that cannot be read keeps its last answer and says when that was."""
    lists = Lists(doc)
    out = dict(version=1, generatedAt=stamp(now), days=DAYS, source=CROSSINGS_PAGE,
               listsRead=[dict(by=a["by"], url=a["url"], publishedAt=a["publishedAt"]) for a in lists.about.values()])

    def part(name, make):
        try:
            out[name] = dict(make(), ok=True, checkedAt=stamp(now))
        except Exception as error:   # a source's bad answer must not lose the other part
            print(f"::warning title=Listed ships::{name} not read: {type(error).__name__}: {str(error)[:160]}")
            if isinstance(previous.get(name), dict):
                out[name] = dict(previous[name], ok=False)

    def crossed():
        rows, left_out = crossings(json.loads(fetch(MATCHES_URL)), lists, now)
        return dict(rows=rows, **left_out)

    if USE_TRACKER_MATCHES:
        part("crossings", crossed)
    bypass = {}

    def oil(which):
        if not bypass:
            bypass["both"] = at_sea(json.loads(fetch(BYPASS_URL)), lists, now)
        return bypass["both"][which]
    part("transfers", lambda: oil(0))
    part("loadings", lambda: oil(1))
    return out


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main(folder=DATA):
    folder = Path(folder)
    doc = load(folder / "listed-vessels.json")
    if not doc:
        print("::notice::The official lists of ships have not been read yet.")
        return 0
    out = update(load(folder / "listed-ships.json"), doc, datetime.now(timezone.utc))
    write_json(folder / "listed-ships.json", out)
    print("Listed ships: " + ", ".join(f"{len(out[p]['rows'])} {p}" for p in ("crossings", "transfers", "loadings") if p in out))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
