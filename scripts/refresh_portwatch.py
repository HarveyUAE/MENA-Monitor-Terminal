"""Compare complete, aligned weeks of public IMF PortWatch shipping estimates."""
import json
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
    try:
        wider = crossings(json.loads(fetch(CROSSINGS_URL)), json.loads(fetch(CROSSINGS_DAY_URL)), now)
    except Exception as error:  # A separate source: the PortWatch week stands without it, and its own date shows its age.
        print("Hormuz crossings unavailable:", type(error).__name__)
        wider = previous.get("crossings")
    if wider:
        result["crossings"] = wider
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
    write_json(OUTPUT, data, indent=2)
    print("Week through", data.get("through", "unavailable"))
