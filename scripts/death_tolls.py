"""How many died, as the reports of one story count it.

A toll rises for days while the first headline keeps its number, and two sides can count the same dead differently. ``newest`` finds the
report whose count should lead the story now; ``others`` lists the counts that still differ from the headline, with who gives them. A total
for a period, a round-up's number, an addition ("12 more killed") and a number for part of the dead are never this event's toll.
"""
import re

import claims
import news_index

MOST = 20           # a count this many times another belongs to a war, not to this event
LEAP = 3            # a toll that grows more than this at once needs two newsrooms: "13 killed", then one outlet's "133"
OUTVOTED = 1.5      # and more outlets that later count this much less overrule it
NAMED = 3           # outlets named for each count
_WORDS = "|".join(news_index.NUMBER_WORDS)
_NUMBER = re.compile(r"\d[\d,.]*\+?|\b(?:" + "|".join([*(w for w in news_index.NUMBER_WORDS if w not in {"zero", "one"}), *news_index.TENS]) + r")\b", re.I)
# The number is not this event's dead: a list of stories, an addition to a toll not given, the dead and the hurt together.
_OTHER_COUNT = re.compile(rf";|\band other (?:\w+ )?news\b|\b(?:latest|live)\s*:|\b(?:another|a further|additional) (?:\d|{_WORDS})|\b(?:\d+|{_WORDS}) (?:\w+ )?(?:more|others?|additional)\b"
                          r"|\b(?:dead|killed)(?: or | and | & |/)(?:injured|wounded|hurt)\b|\b(?:dead|killed), (?:injured|wounded|hurt)(?= (?:in|after|as|by|from|when)\b|$)", re.I)
_ATTACK = r"(?:air ?strike|strike|attack|raid|bombing|shelling|blast|explosion)"
_ONE = re.compile(rf"\b(?:{_ATTACK}|hits?)\b", re.I)
_NAMED = re.compile(rf"\b(?:{_ATTACK}|hits?|missiles?|drones?|rockets?|gunm[ae]n|shooting|death toll)\b", re.I)
_MANY = re.compile(rf"\b(?:across|throughout|{_ATTACK}s)\b", re.I)
_AGAIN = re.compile(rf"\b(?:another|new|fresh|separate|latest|further|renewed) (?:[\w-]+ ){{0,2}}{_ATTACK}", re.I)
# A headline about the dead and not about the attack: "strike that killed 19", "mourners bury 19".
_AFTER = re.compile(r"\b(?:that|which) (?:\w+ )?(?:killed|left)\b|\b(?:bur(?:y|ies|ied)|mourn\w*|funerals?)\b", re.I)


def deaths(title):
    """The dead this headline counts for one event, or 0."""
    title = str(title or "")
    if claims.TOTAL.search(title) or _OTHER_COUNT.search(title):
        return 0
    return news_index.stated_counts(title).get("deaths", 0) or news_index.named_dead(title)


def _uncounted(title):
    return " ".join(_NUMBER.sub("", str(title or "")).split())


def _another(lead, title):
    """Whether the title counts other dead than the lead: a second strike, or a day's strikes under a headline about one."""
    return bool(claims.ORDINAL.search(lead)) != bool(claims.ORDINAL.search(title)) or bool(_AGAIN.search(lead)) != bool(_AGAIN.search(title)) \
        or bool(_ONE.search(lead)) and not _MANY.search(lead) and bool(_MANY.search(title))


def told(lead, members):
    """{deaths: reports, oldest first} from the lead and the reports that tell what its headline tells, whatever number they give."""
    said, found = str(lead.get("title") or ""), {}
    for row in sorted(members, key=lambda m: m["_ts"]):
        title = str(row.get("title") or "")
        if (n := deaths(title)) and (row is lead or not _another(said, title) and claims.role(_uncounted(said), _uncounted(title)) == "carries"):
            found.setdefault(n, []).append(row)
    # "Four killed, including three Iranians": where a fuller headline gives the smaller number too, it counts some of the same dead.
    parts = {n for more, rows in found.items() for n in found if n < more and any(
        re.search(rf"(?<!\d){n}(?!\d)", news_index._plain(row["title"])) for row in rows)}
    ours = deaths(said)
    return {n: rows for n, rows in found.items() if n == ours or n not in parts and max(n, ours) < MOST * min(n, ours or n)}


def outlet(row):
    return str(row.get("source") or "").removesuffix(" (via Google News)")


def outlets(rows):
    return list(dict.fromkeys(map(outlet, rows)))


def standing_counts(found):
    """``told`` without the numbers that their own outlet has since replaced: an outlet stands behind the last one it gave."""
    last = {}
    for n, row in sorted(((n, row) for n, rows in found.items() for row in rows), key=lambda pair: (pair[1]["_ts"], pair[0])):
        last[outlet(row)] = n
    still = {n: [row for row in rows if last[outlet(row)] == n] for n, rows in found.items()}
    return {n: rows for n, rows in still.items() if rows}


def supported(rows, lead, standing, newsrooms):
    """Whether the site can show a count: a report at least as good as the lead gives it (``standing``, lower is better), or two outlets
    do and ``newsrooms`` finds an independent one among them."""
    return any(standing(row) <= standing(lead) for row in rows) or len(outlets(rows)) > 1 and newsrooms(rows) > 0


def newest(lead, members, standing, newsrooms, leads=lambda row: True):
    """The report to lead with once later ones count more dead, or once two outlets or a correction count fewer and nobody stands behind the
    lead's number any more. The lead when there is none. ``leads`` says whether a headline could stand for the story at all."""
    ours = deaths(lead.get("title"))
    if not ours:
        return lead
    counts = standing_counts(told(lead, members))

    def outvoted(n):
        later = {outlet(row) for m, rows in counts.items() if m * OUTVOTED < n for row in rows if row["_ts"] > counts[n][-1]["_ts"]}
        return len(later) > max(1, len(outlets(counts[n])))

    attack = any(_NAMED.search(row["title"]) for row in [lead, *counts.get(ours, [])])
    later, grown = {}, [(ours, lead["_ts"])]  # a toll grows step by step: the counts that fit, and when each was first given
    for n, every in sorted(counts.items()):
        rows = [row for row in every if row["_ts"] > lead["_ts"] and leads(row) and not _AFTER.search(row["title"])
                and deaths(claims.SECOND_CLAUSE.sub("", row["title"])) == n]
        if not rows or n == ours or not supported(every, lead, standing, newsrooms) or outvoted(n):
            continue
        if n > ours:
            # "30 killed" backs "at least 12 killed". Beside one attack, "Israel kills 31 in Gaza" may be the whole day's dead, so a much
            # higher count needs a report that names an attack or its toll.
            backed = [row for m, same in counts.items() if n < OUTVOTED * m for row in same]
            named = n <= OUTVOTED * ours or not attack or any(_NAMED.search(row["title"]) for row in backed)
            fits = named and (n <= LEAP * max(m for m, first in grown if first < rows[0]["_ts"]) or newsrooms(backed) > 1)
            grown += [(n, rows[0]["_ts"])] if fits else []
        else:
            fits = ours not in counts and (len(outlets(every)) > 1 or any(news_index.CORRECTION.search(row["title"]) for row in rows))
        if fits:
            later[n] = rows
    if not later:
        return lead
    n = max(later) if max(later) > ours else max(later, key=lambda n: (len(outlets(later[n])), later[n][-1]["_ts"]))
    return min(later[n], key=lambda row: (standing(row), -row["_ts"].timestamp()))


def others(lead, members, standing, newsrooms):
    """[{"deaths", "about", "by", "more"}], the headline's count first, when reports that came with it or after it count otherwise.
    A lower count that only earlier reports gave is the past of this toll, not another version of it."""
    found, ours = told(lead, members), deaths(lead.get("title"))
    if not ours:
        return []
    still = standing_counts(found)
    still.setdefault(ours, [lead])
    since = found[ours][0]["_ts"]
    still = {n: rows if n == ours else [row for row in rows if row["_ts"] >= since] for n, rows in still.items()}
    rival = {n: rows for n, rows in still.items() if n != ours and rows and supported(rows, lead, standing, newsrooms)
             and set(outlets(rows)) - set(outlets(still[ours]))}
    if not rival:
        return []

    def line(n):
        rows = sorted(still[n], key=lambda row: (standing(row), row["_ts"]))
        names = outlets(rows)
        rough = [re.search(rf"\b({news_index._ABOUT}) {n}\b", news_index._plain(row["title"]), re.I) for row in rows]
        entry = {"deaths": n, "by": names[:NAMED]}
        if all(rough):
            entry["about"] = rough[0][1].lower()
        if len(names) > NAMED:
            entry["more"] = len(names) - NAMED
        return entry
    shown = sorted(rival, key=lambda n: (-len(outlets(rival[n])), -n))[:2]
    return [line(ours), *map(line, sorted(shown, reverse=True))]
