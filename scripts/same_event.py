"""Which reports tell of the same event.

``groups(rows, apart, together)`` sorts a wire edition into stories. Every pair of reports gets a score from the wording of both: how much
of each headline the other one also tells, in its headline or its opening text, how far apart they were published, and whether they name
another place, figure, price move or speaker. Two stories join only when their reports match on the whole. One report that resembles both
("Oil jumps as Trump weighs strikes" between the oil story and Iran's answer to Trump) no longer chains them into one.

The weights were fitted on reports labelled by AI readers (scripts/fit_same_event.py, tests/fixtures/same-event-benchmark.json.gz). Nothing here
says that a report is true, and no model or outside service is asked.
"""
import heapq
import math
import re
from functools import lru_cache

import claims

WINDOW_HOURS = 36       # two reports further apart than this are not compared; a longer story holds together through those between them
UNLIKE, ALIKE = -6.0, 6.0     # the score of a pair that was not compared, and the most one pair can count for
CLOSEST = .8            # two stories match as well as their closest pair (this share) and all their pairs on average (the rest)
JOIN = -0.3             # they join above this match
STRANGERS = -4.0        # and not when their reports are this far apart on average, however alike one pair is
EDITION = 500           # a word's rarity needs an edition to measure it: in a shorter list, a word of the trade still counts as common

FIGURE = re.compile(r"(?<![\w#.])\d{1,3}(?:,\d{3})*(?:\.\d+)?(?!\w)")
PRICE_MOVE = re.compile(
    r"\b(?:oil|crude|brent|gold|copper|stocks?|shares|bourse|futures|yields?|markets?|wall street|rial|lira)\b.*"
    r"\b(?:rises?|rose|jump\w*|surge\w*|climb\w*|gain\w*|soar\w*|falls?|fell|drop\w*|slid\w*|slip\w*|steady|settle\w*|flat|close\w*|higher|lower|"
    r"weigh\w*|ends?|up|down|low|high)\b", re.I)
# Log-odds that two reports tell of one event. "told" is the share of one headline's content that the other report also has.
WEIGHTS = {
    "start": -8.33, "words": 0.663, "ideas": -1.78, "text_ideas": 1.26, "text_words": 4.89, "told_most": 2.91, "told_least": 4.48,
    "hours": -3.11, "same_outlet": -0.848, "other_site": -1.3, "other_country": -1.78, "one_price": -2, "both_prices": 1.34,
    "one_reacts": -0.301, "other_speaker": -1.85, "same_desk": 0.872, "rarest": 2.72, "shared": 1.63, "other_figure": -0.575,
}


class Report:
    """What the comparison reads from one report."""
    __slots__ = ("words", "ideas", "text_ideas", "text_words", "sites", "countries", "figures", "price", "reacts", "speaker", "hours", "outlet", "desk")

    def __init__(self, row, tokens, words, hours):
        """``tokens`` turns a text into its telling words; ``words`` are the headline's."""
        title, excerpt = str(row.get("title") or ""), " ".join(str(row.get("summary") or "").split())
        what, sites, countries = claims.ideas(title)
        text = claims.ideas(f"{title}. {excerpt[:320]}")
        self.words, self.hours = frozenset(words), hours
        self.ideas = what | sites | countries
        self.text_ideas = self.ideas | text[0] | text[1] | text[2]
        self.text_words = tokens(f"{title}. {excerpt}"[:420])
        self.sites, self.countries = sites or text[1], countries
        self.figures = frozenset(FIGURE.findall(title))
        self.price, self.reacts = bool(PRICE_MOVE.search(title)), claims.reacts(title)
        self.speaker = claims.statement_speaker(title) if self.reacts else set()
        self.outlet = str(row.get("source") or "").removesuffix(" (via Google News)")
        self.desk = row.get("theatre")


@lru_cache(maxsize=16384)
def common(word):
    """Whether the word names a country or a kind of event ("strike", "sanctions") that every edition is full of."""
    return not _TRADE.isdisjoint({word, *claims.ideas(word)[0], *claims.ideas(word)[2]})


_TRADE = frozenset(name for name, _ in (*claims.FAMILIES, *claims.COUNTRIES))


def rarity(sets):
    """{word: weight} for one kind of wording. A word in every other headline says little about which event a report tells."""
    seen = {}
    for words in sets:
        for word in words:
            seen[word] = seen.get(word, 0) + 1
    edition = max(len(sets), EDITION)
    return {word: math.log(1 + edition / (max(n, .05 * edition) if common(word) else n)) for word, n in seen.items()}


class Edition:
    """Scores any two reports of one wire edition. A word's weight depends on how many of its reports use it."""

    def __init__(self, reports):
        self.reports = reports
        self.rare = {kind: rarity([getattr(r, kind) for r in reports]) for kind in ("words", "ideas", "text_ideas", "text_words")}
        self.mass = {kind: [sum(map(rare.__getitem__, getattr(r, kind))) for r in reports] for kind, rare in self.rare.items()}
        self.norm = {kind: [math.sqrt(sum(self.rare[kind][w] ** 2 for w in getattr(r, kind))) for r in reports] for kind in ("text_ideas", "text_words")}

    def _overlap(self, kind, i, j):
        """Shared share of both wordings together, 0 to 1."""
        rare, a, b = self.rare[kind], getattr(self.reports[i], kind), getattr(self.reports[j], kind)
        shared = sum(map(rare.__getitem__, a & b))
        total = self.mass[kind][i] + self.mass[kind][j] - shared
        return shared / total if total else 0.0

    def _cosine(self, kind, i, j):
        rare, size = self.rare[kind], self.norm[kind][i] * self.norm[kind][j]
        return sum(rare[w] ** 2 for w in getattr(self.reports[i], kind) & getattr(self.reports[j], kind)) / size if size else 0.0

    def told(self, i, j):
        """The share of headline i's content that report j also gives, in its headline or opening text."""
        rare, mine = self.rare["text_ideas"], self.reports[i].ideas
        total = sum(rare[w] for w in mine)
        return sum(rare[w] for w in mine & self.reports[j].text_ideas) / total if total else 0.0

    def features(self, i, j):
        a, b = self.reports[i], self.reports[j]
        shared = a.words & b.words
        told = self.told(i, j), self.told(j, i)
        return {
            "start": 1.0, "words": self._overlap("words", i, j), "ideas": self._overlap("ideas", i, j),
            "text_ideas": self._cosine("text_ideas", i, j), "text_words": self._cosine("text_words", i, j),
            "told_most": max(told), "told_least": min(told), "hours": abs(a.hours - b.hours) / WINDOW_HOURS,
            "same_outlet": float(a.outlet == b.outlet),
            "other_site": float(bool(a.sites and b.sites) and a.sites.isdisjoint(b.sites)),
            "other_country": float(bool(a.countries - b.countries) and bool(b.countries - a.countries)),     # Israel in Gaza, Israel in Lebanon
            "one_price": float(a.price != b.price), "both_prices": float(a.price and b.price), "one_reacts": float(a.reacts != b.reacts),
            "other_speaker": float(bool(a.speaker and b.speaker) and a.speaker.isdisjoint(b.speaker)), "same_desk": float(a.desk == b.desk),
            "rarest": max(map(self.rare["words"].__getitem__, shared), default=0.0) / 6, "shared": min(len(shared), 6) / 6,
            "other_figure": float(bool(a.figures and b.figures) and a.figures.isdisjoint(b.figures)),
        }

    def score(self, i, j):
        """Above 0 the two more likely tell of one event than not."""
        total = sum(WEIGHTS[name] * value for name, value in self.features(i, j).items())
        return max(UNLIKE, min(ALIKE, total))

    def near(self):
        """Every pair (i, j) close enough in time to compare that shares at least two words."""
        holders = {}
        for j in sorted(range(len(self.reports)), key=lambda i: self.reports[i].hours):
            report, shared = self.reports[j], {}
            for word in report.words | report.text_ideas:
                for i in holders.setdefault(word, []):
                    shared[i] = shared.get(i, 0) + 1
                holders[word].append(j)
            for i, n in shared.items():
                if n > 1 and report.hours - self.reports[i].hours <= WINDOW_HOURS:
                    yield i, j

    def pairs(self):
        """{(i, j): score} both ways, for the pairs with something to tell them alike."""
        found = {}
        for i, j in self.near():
            if (score := self.score(i, j)) > UNLIKE:
                found[i, j] = found[j, i] = score
        return found


def groups(edition, apart=lambda left, right: False, together=()):
    """Lists of report numbers, one list a story. ``together`` starts some of them as one story; ``apart`` says that two stories, given as
    lists of report numbers, must never join."""
    members = {i: [i] for i in range(len(edition.reports))}
    total, closest = {}, {}         # story -> {story: sum of their pair scores above UNLIKE}, {story: their closest pair}
    for (i, j), score in edition.pairs().items():
        total.setdefault(i, {})[j] = score - UNLIKE
        closest.setdefault(i, {})[j] = score

    def match(a, b):
        whole = UNLIKE + total[a][b] / (len(members[a]) * len(members[b]))
        return CLOSEST * closest[a][b] + (1 - CLOSEST) * whole if whole > STRANGERS else UNLIKE

    def join(a, b):
        """Story b becomes part of story a."""
        members[a] += members.pop(b)
        for table, both in ((total, float.__add__), (closest, max)):
            mine, other = table.setdefault(a, {}), table.pop(b, {})
            mine.pop(b, None)
            other.pop(a, None)
            for c, value in other.items():
                mine[c] = both(mine[c], value) if c in mine else value
                del table[c][b]
                table[c][a] = mine[c]

    for first, *rest in together:
        for other in rest:
            join(first, other)
    version, queue, blocked = dict.fromkeys(members, 0), [], set()

    def offer(a, b):
        if (value := match(a, b)) > JOIN and frozenset((a, b)) not in blocked:
            a, b = sorted((a, b))
            heapq.heappush(queue, (-value, a, b, version[a], version[b]))

    for a in members:
        for b in total.get(a, ()):
            if a < b:
                offer(a, b)
    while queue:
        _, a, b, seen_a, seen_b = heapq.heappop(queue)
        if a not in members or b not in members or (version[a], version[b]) != (seen_a, seen_b):
            continue
        if apart(members[a], members[b]):
            blocked.add(frozenset((a, b)))
            continue
        # What could not join one part of a story cannot join the whole.
        blocked |= {frozenset((a, *(pair - {b}))) for pair in blocked if b in pair}
        version[a] += 1
        join(a, b)
        for c in total[a]:
            offer(a, c)
    return [sorted(group) for group in members.values()]
