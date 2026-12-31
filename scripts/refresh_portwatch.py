"""Compare complete, aligned weeks of public IMF PortWatch shipping estimates."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from atomic_io import write_json
from refresh_signals import read

OUTPUT = Path(__file__).resolve().parents[1] / "data/portwatch.json"
LAYER = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
         "Daily_Chokepoints_Data/FeatureServer/0")
ROUTES = {"chokepoint6": "Strait of Hormuz", "chokepoint4": "Bab el-Mandeb Strait",
          "chokepoint1": "Suez Canal"}
URL = LAYER + "/query?" + urlencode(dict(
    f="json", where="portid IN ('chokepoint1','chokepoint4','chokepoint6')",
    outFields="date,portid,portname,n_total", orderByFields="date DESC",
    resultRecordCount=99, returnGeometry="false"))


# Week on week, a strait that stays shut reads as "no change", so each count is also set against an ordinary year: the
# last full year before that passage's own disruption. The years are fixed, because a moving average would absorb the
# disruption. Red Sea traffic had already halved by 2024, so 2025 would make Suez look above normal.
USUAL_YEARS = {"chokepoint1": 2023, "chokepoint4": 2023, "chokepoint6": 2025}
USUAL_URL = LAYER + "/query?" + urlencode(dict(
    f="json", where=" OR ".join(f"(portid='{port}' AND date >= DATE '{year}-01-01' AND date <= DATE '{year}-12-31')"
                                for port, year in USUAL_YEARS.items()),
    groupByFieldsForStatistics="portid", returnGeometry="false", outStatistics=json.dumps([
        dict(statisticType="sum", onStatisticField="n_total", outStatisticFieldName="ships"),
        dict(statisticType="count", onStatisticField="n_total", outStatisticFieldName="days")])))


def usual(payload):
    """{passage: (average ships a week, year)}. Every passage needs a nearly complete year."""
    found = {}
    for feature in payload["features"]:
        row = feature["attributes"]
        ships, days = row["ships"], row["days"]
        if row["portid"] not in ROUTES or not 360 <= days <= 366 or not ships > 0:
            raise ValueError("incomplete reference year")
        found[ROUTES[row["portid"]]] = (round(ships / days * 7), USUAL_YEARS[row["portid"]])
    if set(found) != set(ROUTES.values()):
        raise ValueError("missing passage in reference year")
    return found


# Yanbu is left out: PortWatch has counted almost no calls there since August, while tankers were reported hiding theirs.
# Ports whose traffic shows cargo leaving the Gulf by another way: inside Hormuz, on the coast outside it, and on the Red Sea. The names
# shown are ours; the next is PortWatch's own, checked in case an id is given to another port. The number is an average week of 2025,
# summed from PortWatch on 25 December 2026: the query is slow, and the year does not change.
PORTS_LAYER = LAYER.replace("Daily_Chokepoints_Data", "Daily_Ports_Data")
PORTS = {
    "port744": ("Jebel Ali", "Inside Hormuz", "Jebel Ali", 177), "port275": ("Dammam", "Inside Hormuz", "Dammam", 39), "port2026": ("Hamad", "Inside Hormuz", "Hamad Port", 23),
    "port1090": ("Ras Laffan", "Inside Hormuz", "Ras Laffan", 33), "port1341": ("Umm Qasr", "Inside Hormuz", "Umm Qasr", 61), "port106": ("Bandar Abbas (Shahid Rajaee)", "Inside Hormuz", "Bandar Shahid Rajaee", 20),
    "port362": ("Fujairah", "Outside Hormuz", "Fujairah", 73), "port561": ("Khor Fakkan", "Outside Hormuz", "Khor Fakkan", 8), "port988": ("Sohar", "Outside Hormuz", "Port of Sohar", 46),
    "port746": ("Salalah", "Outside Hormuz", "Salalah", 30), "port518": ("Jeddah", "Red Sea", "Jeddah", 59),
}
PORTS_WHERE = f"portid IN ({','.join(repr(p) for p in PORTS)})"
PORTS_URL = PORTS_LAYER + "/query?" + urlencode(dict(f="json", where=PORTS_WHERE, outFields="date,portid,portname,portcalls", orderByFields="date DESC",
                                                     resultRecordCount=30 * len(PORTS), returnGeometry="false"))
PORTS_YEAR = 2025


def port_calls(payload, now):
    """Ship calls at each port in the last full week all of them have and the week before."""
    if payload.get("error"):
        raise ValueError(str(payload["error"])[:120])
    days = {port: {} for port in PORTS}
    for feature in payload["features"]:
        row = feature["attributes"]
        port, day, n = row["portid"], date.fromisoformat(row["date"]), row["portcalls"]
        if type(n) is not int or not 0 <= n <= 1000 or day in days[port]:
            raise ValueError("invalid port calls")
        if row["portname"] != PORTS[port][2]:
            raise ValueError(f"{port} is now {row['portname']}")
        days[port][day] = n
    common = set.intersection(*(set(d) for d in days.values()))
    end = max((e for e in common if all(e - timedelta(days=i) in common for i in range(14))), default=None)
    if not end or not timedelta(0) <= now.date() - end <= timedelta(days=21):
        raise ValueError("no recent two weeks")
    week = lambda port, back: sum(days[port][end - timedelta(days=back + i)] for i in range(7))
    return dict(through=end.isoformat(), year=PORTS_YEAR, rows=[dict(name=name, group=group, current=week(port, 0), prior=week(port, 7), usual=usual)
                                                                for port, (name, group, _, usual) in PORTS.items()])


def share_of_usual(row):
    """"4% of 2025 average", or "" for a row without a reference year."""
    average, year, now = row.get("usual"), row.get("usualYear"), row.get("current")
    if not (isinstance(average, int) and average > 0 and year and isinstance(now, int)):
        return ""
    share = round(100 * now / average)
    return f"{'under 1' if now and not share else share}% of {year} average"


# PortWatch has to see a ship cross. This independent tracker also counts one that disappears on one side of Hormuz and
# reappears on the other, so it finds several times more. It includes small vessels and has no ordinary year to compare
# with, so it is published beside the PortWatch count and never as a share of it. Reuse is under CC BY 4.0 with credit.
CROSSINGS_PAGE = "https://hormuz.data-tracking.net/"
CROSSINGS_URL = CROSSINGS_PAGE + "api/crossings/daily?days=17"
CROSSINGS_DAY_URL = CROSSINGS_PAGE + "api/summary?hours=24"
# The same tracker's estimate of the oil that tankers carried out through Hormuz (each taken as 95% full). It is a low one:
# most large tankers cross with their signal off. A ship that reappears is dated back to its passage, so the latest week
# still fills up and is not compared with the week before. Its Bab el-Mandeb count has daily crossings from 7 December 2026.
OIL_URL = CROSSINGS_PAGE + "api/oil_export/daily?days=17"
BAB_URL = CROSSINGS_PAGE + "api/bab/daily?days=17"
# Its other counts of what moves in and around the strait: gas carriers and dry cargo through Hormuz, and the crude that
# leaves without crossing it. Fujairah lies outside the strait, at the end of Abu Dhabi's pipeline.
GAS_URL = CROSSINGS_PAGE + "api/gas_export/daily?days=17"
CARGO_URL = CROSSINGS_PAGE + "api/dry_cargo?hours=168"
FUJAIRAH_URL = CROSSINGS_PAGE + "api/bypass?hours=168"
LOADINGS_SHOWN = 8


def crossings(daily, summary, now):
    """Hormuz crossings in the last seven full UTC days, the seven before, and the last 24 hours when that is current."""
    days = {}
    for row in daily:
        day, n = date.fromisoformat(row["day"]), row["count"]
        if type(n) is not int or not 0 <= n <= 500:
            raise ValueError("invalid crossing count")
        days.setdefault(day, 0)
        if row["direction"] in ("inbound", "outbound"):   # "in_strait" is ships present, not crossings
            days[day] += n
    end = now.date() - timedelta(days=1)
    dates = [end - timedelta(days=i) for i in reversed(range(14))]
    if any(day not in days for day in dates):
        raise ValueError("incomplete crossing days")
    counts = [days[day] for day in dates]
    out = dict(source="hormuz.data-tracking.net", url=CROSSINGS_PAGE, through=end.isoformat(),
               prior=sum(counts[:7]), current=sum(counts[7:]), checked=now.isoformat())
    polled = datetime.fromisoformat(str(summary.get("last_poll")).replace("Z", "+00:00"))
    total, both = summary.get("total_crossings"), [summary.get("inbound"), summary.get("outbound")]
    if (summary.get("period_hours") == 24 and timedelta(0) <= now - polled <= timedelta(hours=6)
            and all(type(n) is int and 0 <= n <= 500 for n in (total, *both)) and total == sum(both)):
        out["day"] = dict(total=total, inbound=both[0], outbound=both[1], to=polled.isoformat(timespec="seconds"))
    return out


def oil_out(payload, now, watched):
    """Estimated barrels a day out through Hormuz in the last seven full UTC days. `watched` holds the days on which the
    tracker counted any ship there: it lists no oil row for a day without a tanker, nor for a day it was not running."""
    end = now.date() - timedelta(days=1)
    days = {}
    for row in payload["days"]:
        day, barrels = date.fromisoformat(row["day"]), row["total_barrels"]
        ships = row["crude"]["ships"] + row["petrochem"]["ships"]
        if day in days or type(barrels) is not int or not 0 <= barrels <= 60_000_000 or not 0 <= ships <= 200:
            raise ValueError("invalid oil estimate")
        days[day] = (barrels, ships)
    week = [end - timedelta(days=i) for i in range(7)]
    if not days or any(day not in days and day not in watched for day in week):
        raise ValueError("incomplete oil days")
    rows = [days.get(day, (0, 0)) for day in week]
    return dict(through=end.isoformat(), current=round(sum(b for b, _ in rows) / 7), tankers=sum(n for _, n in rows))


def bab_crossings(payload, now):
    """Bab el-Mandeb crossings, both directions, in the last seven full UTC days."""
    end = now.date() - timedelta(days=1)
    days = {date.fromisoformat(row["day"]): (row["northbound"], row["southbound"]) for row in payload["days"]}
    counts = [days[end - timedelta(days=i)] for i in range(7)]   # a missing day is an error, never a quiet day
    if any(type(n) is not int or not 0 <= n <= 500 for pair in counts for n in pair):
        raise ValueError("invalid Bab el-Mandeb count")
    return dict(through=end.isoformat(), current=sum(map(sum, counts)))


def daily_sums(rows, now, watched, fields, limit, weeks=1):
    """Sums over each of the last `weeks` runs of seven full UTC days, newest first. The tracker lists no row for a day with
    nothing to count, so such a day is zero only if it counted some ship in the strait that day (`watched`)."""
    days = {}
    for row in rows:
        day, values = date.fromisoformat(row["day"]), [row[field] for field in fields]
        if day in days or any(type(v) is not int or not 0 <= v <= limit for v in values):
            raise ValueError("invalid daily figures")
        days[day] = values
    end = now.date() - timedelta(days=1)
    sums = []
    for week in range(weeks):
        dates = [end - timedelta(days=7 * week + i) for i in range(7)]
        if any(day not in days and day not in watched for day in dates):
            raise ValueError("incomplete days")
        sums.append([sum(values) for values in zip(*(days.get(day, [0] * len(fields)) for day in dates))])
    return end.isoformat(), sums


def gas_out(payload, now, watched):
    """Tonnes of LNG and LPG out through Hormuz in the last seven full UTC days, each carrier taken as 95% full."""
    through, [(tons, ships)] = daily_sums(payload["days"], now, watched, ("tons", "ships"), 5_000_000)
    return dict(through=through, current=tons, ships=ships)


def dry_cargo(payload, now, watched):
    """Bulk, container and general cargo ships through Hormuz, both ways, in the last seven full UTC days."""
    through, [(ships, inward, outward)] = daily_sums(payload["days"], now, watched, ("ships", "in_tons", "out_tons"), 20_000_000)
    return dict(through=through, current=ships, tonsIn=inward, tonsOut=outward)


def plain(value, limit):
    """A ship's own broadcast text: letters, digits and simple marks only."""
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,/'()&-]", " ", str(value or ""))).strip()[:limit]


def fujairah(payload, now, watched):
    """Crude loaded at Fujairah, in barrels a day, and the latest tankers that left with it, each taken as 95% full. Also the
    oil passed between ships in the Gulf of Oman and then carried out of the region, less what is counted elsewhere."""
    made = datetime.fromisoformat(str(payload["generated"]).replace("Z", "+00:00"))
    if not timedelta(minutes=-10) <= now - made <= timedelta(hours=6):
        raise ValueError("old Fujairah figures")
    through, sums = daily_sums(payload["days"], now, watched, ("barrels", "calls"), 60_000_000, weeks=2)
    usual_rate = payload.get("prewar_bbl_per_day")
    ships = []
    for call in payload["calls"]:
        if call["status"] != "counted" or not call["left"] or not plain(call["name"], 40):
            continue
        left, barrels = datetime.fromisoformat(call["left"]), call["barrels"]
        if left > now or type(barrels) is not int or not 0 < barrels <= 5_000_000:
            raise ValueError("invalid loading")
        ships.append((left, dict(name=plain(call["name"], 40), flag=plain(call["flag"], 2), barrels=barrels,
                                 left=left.date().isoformat(), to=plain(call["destination"], 30))))
    ships.sort(key=lambda pair: pair[0], reverse=True)
    out = dict(through=through, current=round(sums[0][0] / 7), loadings=sums[0][1], prior=round(sums[1][0] / 7),
               priorLoadings=sums[1][1], ships=[ship for _, ship in ships[:LOADINGS_SHOWN]])
    if type(usual_rate) is int and 0 < usual_rate <= 5_000_000:
        out["usual"] = usual_rate   # the source's average for 2025
    try:
        _, [(barrels, moved)] = daily_sums(payload["sts"]["exports"], now, watched, ("barrels", "transfers"), 60_000_000)
        out["atSea"] = dict(current=round(barrels / 7), transfers=moved)
    except (KeyError, TypeError, ValueError):   # the loadings stand without it
        pass
    return out


def millions(barrels):
    return f"{barrels / 1e6:.1f} million barrels a day"


def recent(row, now):
    """The day a figure runs to, or None when it is missing, malformed or more than four days old."""
    try:
        through = date.fromisoformat(row["through"])
    except (KeyError, TypeError, ValueError):
        return None
    return through if type(row.get("current")) is int and row["current"] >= 0 and 0 <= (now.date() - through).days <= 4 else None


def portwatch_line(row, through):
    text = f"{row['name']}: {row['current']} vessel transits in the week to {through.day} {through:%b}, against {row['prior']} the week before"
    share = share_of_usual(row)
    if share:
        text += (f" and an average of {row['usual']} a week in {row['usualYear']}. That is {share} for ships "
                 "broadcasting their position; PortWatch misses ships with transponders off, so real traffic may be higher")
    return text


def counted(number, noun):
    return f"{number + 0} {noun}{'' if number == 1 else 's'}"


def fujairah_lines(row, week):
    title = (f"Crude loaded at Fujairah, which avoids Hormuz: an estimated {millions(row['current'])} on {counted(row['loadings'], 'tanker')} {week}, "
             f"against {millions(row['prior'])} on {row['priorLoadings'] + 0} the week before")
    if row.get("usual"):
        title += f". The source gives {millions(row['usual'])} as the 2025 average"
    note = ("Each tanker is taken as 95% full and dated when it leaves, so one large tanker moves a week by about 0.3 million. Mid-size tankers at "
            "the port are left out, and the latest days can still be revised.")
    sea = row.get("atSea")
    if isinstance(sea, dict) and type(sea.get("current")) is int and sea["current"]:
        note += f" A further {millions(sea['current'])} left after transfer between ships in the Gulf of Oman."
    return title, note


def estimates(data, now):
    """{theatre: rows} for the reviews of theatre levels, chokepoints and scenario odds. The label "estimate" marks them there:
    a review may use them to judge scale, but no level or probability moves on them alone."""
    out, data = {"hormuz": [], "gulf": [], "redsea": []}, data if isinstance(data, dict) else {}

    def add(theatre, title, note, through, publisher="hormuz.data-tracking.net", url=CROSSINGS_PAGE):
        out[theatre].append(dict(title=title, note=note, url=url, publisher=publisher, origin=publisher, label="estimate", grade="",
                                 publishedAt=f"{through.isoformat()}T23:59:59+00:00", story=None, severity=1, home=theatre))

    def portwatch():
        week = date.fromisoformat(data["through"])
        for row in data["rows"] if data.get("ok") and 0 <= (now.date() - week).days <= 14 else []:
            add("hormuz" if "Hormuz" in row["name"] else "redsea", portwatch_line(row, week), "", week, "IMF PortWatch", "https://portwatch.imf.org/")

    def tracked(key, build):
        def one():
            if through := recent(data.get(key), now):
                build(data[key], f"in the week to {through.day} {through:%b}", through)
        return one

    # A malformed figure is left out by itself: it must not stop the reviews that read the others.
    for part in (portwatch,
                 tracked("crossings", lambda row, _, day: add("hormuz", f"Hormuz crossings: {crossings_note(data, now)}", "", day)),
                 tracked("oilOut", lambda row, week, day: add(
                     "hormuz", f"Oil out through Hormuz, a low estimate: {millions(row['current'])} {week}, from {counted(row['tankers'], 'tanker')} found to have left",
                     "Most large tankers cross with their signal off, so this is a small part of the oil that moves. Never set it against "
                     "total exports from other sources.", day)),
                 tracked("gasOut", lambda row, week, day: add(
                     "hormuz", f"Gas out through Hormuz, a low estimate: {row['current']:,} tonnes of LNG and LPG {week}, on {counted(row['ships'], 'carrier')}",
                     "Only carriers whose passage was found.", day)),
                 tracked("dryCargo", lambda row, week, day: add(
                     "hormuz", f"Dry cargo through Hormuz: {row['current']} bulk, container and general cargo ships {week}, both ways",
                     "Only ships whose passage was found.", day)),
                 tracked("fujairah", lambda row, week, day: add("gulf", *fujairah_lines(row, week), day)),
                 tracked("babCrossings", lambda row, week, day: add(
                     "redsea", f"Bab el-Mandeb, by a second tracker: {row['current']} crossings {week}",
                     "It also counts ships whose signal disappeared on the way, so it is not comparable with PortWatch.", day))):
        try:
            part()
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def crossings_note(data, now):
    """One sentence on the wider count, or "" when it is missing or more than four days old."""
    row = (data or {}).get("crossings") or {}
    try:
        through = date.fromisoformat(row["through"])
    except (KeyError, TypeError, ValueError):
        return ""
    if not isinstance(row.get("current"), int) or not 0 <= (now.date() - through).days <= 4:
        return ""
    return (f"{row['source']}, a tracker that also counts ships whose signal disappeared on the way, found {row['current']} "
            f"crossings in the week to {through.day} {through:%b}. It includes small vessels such as tugs and yachts, so it is not "
            "comparable with the PortWatch count, and recent days can still rise")


def weekly(payload, today):
    series = {key: {} for key in ROUTES}
    for feature in payload["features"]:
        row = feature["attributes"]
        key = row["portid"]
        if ROUTES[key] != row["portname"]:
            raise ValueError("route mismatch")
        day = date.fromisoformat(row["date"])
        if day >= today:
            continue
        n = row["n_total"]
        if n is None:
            continue
        if type(n) is not int or n < 0 or day in series[key]:
            raise ValueError("invalid daily count")
        series[key][day] = n

    common = set.intersection(*(set(days) for days in series.values()))
    for end in sorted(common, reverse=True):
        dates = [end - timedelta(days=i) for i in reversed(range(14))]
        if not common.issuperset(dates):
            continue
        rows = []
        for key, days in series.items():
            values = [days[day] for day in dates]
            rows.append(dict(name=ROUTES[key], prior=sum(values[:7]), current=sum(values[7:])))
        return dict(through=end.isoformat(), rows=rows)
    raise ValueError("no common two-week window")


def refresh(previous, now, fetch=read):
    result = dict(checked=now.isoformat(), ok=False)
    from strategic_analysis import compare, comparable_days
    result = {**result, "capacityComparison": None}
    live_crossings = False
    watched = set()
    try:
        daily = json.loads(fetch(CROSSINGS_URL))
        # Ships present that day. A crossing is dated back when a ship reappears, so it can fall on a day of outage.
        watched = {date.fromisoformat(row["day"]) for row in daily if row["direction"] == "in_strait" and row["count"] > 0}
        wider = crossings(daily, json.loads(fetch(CROSSINGS_DAY_URL)), now)
        live_crossings = True
    except Exception as error:  # A separate source: the PortWatch week stands without it, and its own date shows its age.
        print("Hormuz crossings unavailable:", type(error).__name__)
        wider = previous.get("crossings")
    if wider:
        result["crossings"] = wider
    for key, url, build in (("oilOut", OIL_URL, oil_out), ("gasOut", GAS_URL, gas_out), ("dryCargo", CARGO_URL, dry_cargo),
                            ("fujairah", FUJAIRAH_URL, fujairah), ("babCrossings", BAB_URL, lambda payload, at, _: bab_crossings(payload, at))):
        try:
            payload = json.loads(fetch(url))
            part = build(payload, now, watched)
            if key == "oilOut" and live_crossings:
                try:
                    if not comparable_days(daily, payload, now.date() - timedelta(days=1)):
                        raise ValueError("missing observations")
                    prior = oil_out(payload, now - timedelta(days=7), watched)
                    comparison = compare(wider, part, prior)
                    if comparison:
                        comparison["oilDays"] = sum(1 for r in payload["days"]
                            if 1 <= (now.date() - date.fromisoformat(r["day"])).days <= 14)
                        result["capacityComparison"] = comparison
                except (TypeError, KeyError, ValueError):
                    pass  # No comparable prior week. Keep the current observation.
        except Exception as error:  # Each stands alone; an old one keeps its own date, and the page drops it after five days.
            print(key, "unavailable:", type(error).__name__)
            part = previous.get(key)
        if part:
            result[key] = part
    try:
        result["ports"] = port_calls(json.loads(fetch(PORTS_URL)), now)
    except Exception as error:   # a week that runs a week behind is still worth keeping; its own date shows its age
        print("Port calls unavailable:", type(error).__name__, str(error)[:120])
        if previous.get("ports"):
            result["ports"] = previous["ports"]
    try:
        data = weekly(json.loads(fetch(URL)), now.date())
        if data["through"] < previous.get("through", ""):
            raise ValueError("observation date regressed")
    except Exception as error:
        print("PortWatch unavailable:", type(error).__name__)
        return {**previous, **result}
    try:
        averages = usual(json.loads(fetch(USUAL_URL)))
    except Exception as error:  # The weekly counts stand without it, and the last averages still hold.
        print("PortWatch reference year unavailable:", type(error).__name__)
        averages = {row["name"]: (row["usual"], row["usualYear"]) for row in previous.get("rows", []) if row.get("usualYear")}
    for row in data["rows"]:
        if row["name"] in averages:
            row["usual"], row["usualYear"] = averages[row["name"]]
    return dict(result, **data, ok=True)


if __name__ == "__main__":
    old = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    data = refresh(old, datetime.now(timezone.utc).replace(microsecond=0))
    from fetch_feeds import held_news_urls
    from strategic_analysis import desk
    data.pop("strategy", None)
    try:
        feed = json.loads(OUTPUT.with_name("feed.json").read_text(encoding="utf8"))
        if not feed.get("curatedOnly") and not held_news_urls():
            data["strategy"] = desk(feed, datetime.now(timezone.utc))
    except (OSError, TypeError, KeyError, ValueError, AttributeError) as error:
        print("Strategy unavailable:", type(error).__name__)
    write_json(OUTPUT, data, indent=2)
    print("Week through", data.get("through", "unavailable"))
