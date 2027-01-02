"""Independent observations and alternative readings. Never edits a warning or an alert."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .early_warning import stamp
else:
    from early_warning import stamp

AREAS = {
    "iran": ("IR", "Tehran, Washington and Israel", "further direct exchanges"),
    "gulf": ("AE SA QA KW OM BH", "Gulf authorities and external belligerents", "regional spillover"),
    "hormuz": ("", "Maritime authorities and vessel operators", "further transit disruption"),
    "iraq": ("IQ", "Baghdad and armed groups", "further strikes in Iraq"),
    "lebanon": ("LB SY", "Lebanese, Syrian and Israeli authorities", "wider cross-border fighting"),
    "levant": ("JO IL", "Israel, Palestinian groups and Jordan", "wider regional fighting"),
    "libya": ("LY TN DZ MA", "Maghreb authorities and armed factions", "wider domestic violence"),
    "nile": ("EG", "Egypt and Horn of Africa governments", "renewed confrontation"),
    "redsea": ("YE", "Yemeni actors and shipping operators", "additional conflict-related disruption"),
    "sudan": ("SD", "Sudanese forces and armed groups", "intensified fighting"),
    "turkey": ("TR", "Ankara and regional actors", "further cross-border escalation"),
}
PROTECTION = re.compile(r"shelter.in.place|take cover|remain (?:indoors|in their homes)|ordered departure|evacuat", re.I)


def asserted(pattern, text):
    if not text or re.search(r"\b(?:lifted|terminated|expired|cancelled|canceled|rescinded|withdrawn|ended|drill)\b", text, re.I):
        return False
    return any(pattern.search(part) and not re.search(r"\b(?:no|not|never|exercise only)\b", part, re.I)
               for part in re.split(r"[.!?;\n]", text))


def recent(value, now, hours):
    t = stamp(value)
    return bool(t and 0 <= (now - t).total_seconds() <= hours * 3600)


def valid_link(url, host):
    try:
        p = urlsplit(url)
        return bool(p.scheme == "https" and p.hostname == host and p.netloc == host)
    except (ValueError, TypeError):
        return False


def collect(travel, situation, gps, at, old, allowed):
    records = {k: [] for k in AREAS}
    observed, levels = set(), {}
    prior = old if recent(old.get("at"), at, 6) else {}
    fresh = set()
    for k, (codes, _, _) in AREAS.items():
        for code in codes.split():
            country = travel.get("countries", {}).get(code, {})
            advice, alerts = country.get("us", {}), country.get("alerts", {})
            level = advice.get("level")
            if (type(level) is int and 1 <= level <= 4 and recent(advice.get("checkedAt"), at, 6)
                    and valid_link(advice.get("url"), "travel.state.gov") and allowed(advice["url"])):
                levels[code] = {"value": level, "checked": advice["checkedAt"]}
                before = prior.get("levels", {}).get(code, {})
                if (before and recent(before.get("checked"), at, 12)
                        and stamp(before["checked"]) < stamp(advice["checkedAt"]) and level != before["value"]):
                    records[k].append(dict(kind="advice change", label=f"{code} · US travel level {before['value']} → {level}",
                        url=advice["url"], checked=advice["checkedAt"]))
            if not recent(alerts.get("checkedAt"), at, 6) or alerts.get("triedAt") != alerts["checkedAt"]:
                continue
            fresh.add(code)
            for a in alerts.get("items", []):
                url = a.get("url", "")
                if (a.get("kind") != "Security alert" or not valid_link(url, code.lower()+".usembassy.gov")
                        or url in observed or not allowed(url)
                        or not asserted(PROTECTION, a.get("text")) or re.search(r"\bexercise\b", a["text"], re.I)):
                    continue
                try:
                    date = datetime.strptime(a["date"], "%Y-%m-%d").date()
                except (KeyError, TypeError, ValueError):
                    continue
                if not 0 <= (stamp(alerts["checkedAt"]).date() - date).days <= 1:
                    continue
                observed.add(url)
                records[k].append(dict(kind="embassy", label=f"{code} · Protective language in US security notice · {date} (day only)",
                                       url=url, checked=alerts["checkedAt"]))
    src = situation.get("sources", {}).get("ukmto", {})
    maritime = bool(not situation.get("curatedOnly") and src.get("status") == "ok" and
                    all(recent(v, at, 1) for v in (src.get("checkedAt"), src.get("lastSuccessAt"), situation.get("checkedAt"))))
    if maritime:
        cutoff = min(stamp(src["checkedAt"]), stamp(src["lastSuccessAt"]), stamp(situation["checkedAt"]))
        for e in situation.get("events", []):
            if not e.get("evidenceVersion") or not recent(e.get("firstSeenAt"), at, 24) or not recent(e.get("updatedAt"), at, 24):
                continue
            for r in e.get("reports", []):
                key, name, url = r.get("recordId"), r.get("scope"), r.get("url", "")
                if (name not in ("redsea", "hormuz") or name != e.get("scope") or r.get("kind") != "official"
                        or r.get("source") != "ukmto" or r.get("precision") != "minute"
                        or not key or key in observed or not valid_link(url, "www.ukmto.org") or not allowed(url)
                        or not all(recent(r.get(f), at, 24) for f in ("publishedAt", "firstSeenAt"))):
                    continue
                if any(stamp(t) > cutoff for t in (r["publishedAt"], r["firstSeenAt"],
                            e["firstSeenAt"], e["updatedAt"])):
                    continue
                observed.add(key)
                protective = (r.get("noticeFacts", {}).get("type") == "Advisory" and
                              asserted(re.compile("exercise (?:extreme )?caution|elevated electronic interference|remain vigilant", re.I),
                                       r.get("excerpt")))
                records[name].append(dict(kind="maritime", protective=protective, label=r["title"][:140], url=url,
                                          checked=src["checkedAt"], revision=e["evidenceVersion"], id=key))
    coverage = {"embassies": sorted(fresh), "maritime": maritime}
    if (recent(gps.get("generatedAt"), at, 1) and gps.get("windowHours") == 6
            and re.fullmatch(r"\d+/\d+", str(gps.get("areas", "")))
            and any(recent(s.get("at"), stamp(gps["generatedAt"]), 1) for s in gps.get("scans", []))):
        coverage["aviation"] = {"areas": gps["areas"], "at": gps["generatedAt"], "window": gps["windowHours"]}
    return records, levels, coverage


def build(warning, travel, situation, gps, old, now, allowed):
    if (not recent(warning.get("at"), now, 1) or warning.get("status") not in ("fresh","partial")
            or set(warning.get("theatres", {})) != set(AREAS)):
        return {"status":"unavailable"}
    records, levels, coverage = collect(travel, situation, gps, now, old, allowed)
    output = {}
    for k, (codes, actors, outcome) in AREAS.items():
        row = warning["theatres"][k]
        forward = row["horizons"]["24h"]
        cues = set(forward["preparation"])
        observed = any(r["kind"] == "embassy" or r.get("protective") for r in records[k])
        commitment = "decision" in cues
        posture = bool(cues & {"diplomacy","aviation","civil","readiness","maritime"})
        restraint = bool(forward["review"]["restraintGroups"])
        alternatives = [
            (outcome.capitalize(), commitment and posture and forward.get("groups", 0) >= 2 and forward["review"].get("strictLevel") in ("high","critical"), restraint,
             "Seek a separate, dated decision and implementation by the same actor."),
            ("Precautions without further escalation", posture or observed, commitment,
             "Check whether protective measures expire or are reversed without new violence."),
            ("De-escalation through restraint", restraint, commitment or posture or observed,
             "Look for verified stand-downs and resumed civilian activity."),
        ]
        cases = []
        for label, pro, con, test in alternatives:
            status = ("mixed" if pro and con else "supporting cues" if pro else
                      "contrary cues" if con else "unresolved")
            cases.append(dict(case=label, reading=status, test=test))
        prior = old.get("theatres", {}).get(k, {}) if recent(old.get("at"), now, 1) else {}
        output[k] = dict(actors=actors, cases=cases, notices=records[k], covered=sorted(set(codes.split()) & set(coverage["embassies"])),
                         previous=[x["reading"] for x in prior.get("cases", [])])
    return dict(version=1, at=now.isoformat(), forWarning=warning["at"], coverage=coverage, levels=levels, theatres=output)


def main():
    from atomic_io import write_json
    from fetch_feeds import held_news_urls, news_url_allowed
    base = Path(__file__).resolve().parents[1] / "data"
    def read(file):
        p = base / (file + ".json")
        return json.loads(p.read_text(encoding="utf8")) if p.exists() else {}
    holds = held_news_urls()
    if holds or getattr(holds, "titles", None):
        write_json(base / "warning-context.json", {"status": "unavailable"})
        return
    context = build(read("early-warning"), read("travel-advice"), read("situation"), read("layers/gps"),
                    read("warning-context"), datetime.now(timezone.utc),
                    lambda url: news_url_allowed({"url":url}, holds))
    write_json(base / "warning-context.json", context)


if __name__ == "__main__":
    main()
