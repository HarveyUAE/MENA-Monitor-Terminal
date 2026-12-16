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
        data = weekly(json.loads(fetch(URL)), now.date())
        if data["through"] < previous.get("through", ""):
            raise ValueError("observation date regressed")
        return dict(result, **data, ok=True)
    except Exception as error:
        print("PortWatch unavailable:", type(error).__name__)
        return {**previous, **result}


if __name__ == "__main__":
    old = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    data = refresh(old, datetime.now(timezone.utc).replace(microsecond=0))
    write_json(OUTPUT, data, indent=2)
    print("Week through", data.get("through", "unavailable"))
