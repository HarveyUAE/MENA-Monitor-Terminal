"""The deep brief keeps fact and analysis apart, sends a bad line back once, and never publishes an unsupported one."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import deep_brief as deep
from ai_drafts import DraftError, iso, without_repeats

NOW = datetime(2026, 12, 23, 4, tzinfo=timezone.utc)
PLACES = {"iran": "Tehran", "gulf": "Kuwait", "levant": "Gaza", "iraq": "Basra", "sudan": "Darfur"}
TARGETS = {"Tehran": "refinery", "Kuwait": "airbase", "Gaza": "hospital", "Basra": "terminal", "Darfur": "convoy"}


def report(i, theatre, place, tag="Conflict"):
    return {"t": iso(NOW - timedelta(hours=2)), "title": f"Strike number {i}1 hits {place} {TARGETS[place]} {i}", "source": "Reuters",
            "url": f"https://example.com/{theatre}/{i}", "label": "regional", "theatre": theatre, "tag": tag, "grade": "B2",
            "summary": f"A strike hit the {place} {TARGETS[place]}, number {i}1 this month, officials in {place} said on Tuesday.",
            "eventKey": f"{theatre}{i}", "severity": 4}


def store(tmp_path):
    items = [report(i, theatre, place) for theatre, place in PLACES.items() for i in range(1, 4)]
    files = {"feed": {"items": items, "events": []}, "desk": {"cols": {}}, "wire-archive": {}, "calendar": {}, "calendar-regional": []}
    for name, data in files.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(data))


class Model:
    """Answers each section from the reports in its prompt, with one bad line, then an overview."""
    def __init__(self, title="Strikes hit targets from Tehran to Darfur"):
        self.calls, self.repairs, self.title = 0, 0, title

    def time_left(self):
        return float("inf")

    def complete(self, prompt, max_tokens, task, unlike=""):
        self.calls += 1
        place = next((p for p in PLACES.values() if f"hits {p}" in prompt), "Tehran")
        if "failed a check" in prompt:
            self.repairs += 1
            assert "numbers not in the cited reports: 999" in prompt or "no report" in prompt
            return json.dumps({"points": [{"t": f"A strike hit the third {place} {TARGETS[place]}, officials said.", "why": "It could raise insurance costs.", "s": [3]}]}), "m"
        if "You are the editor" in prompt:
            return json.dumps({
                "title": self.title, "titleS": [1, 2, 3, 4, 5, 6, 7, 8, 9], "bottomLine": "Strikes hit several depots. That could raise costs for the Gulf.", "bottomS": [1],
                "change": "The strikes are wider than before.", "changeS": [1], "onePara": "Depots were hit across the region.", "oneS": [1],
                "keyJudgments": [{"t": "More strikes are likely this week.", "conf": "moderate", "why": "Several depots were hit.", "flip": "A truce.", "s": [1]},
                                 {"t": "A wider war is unlikely.", "conf": "low", "why": "No troops have moved.", "flip": "A mobilisation.", "s": [4]},
                                 {"t": "Losses will likely reach 77 depots.", "conf": "low", "why": "x", "flip": "y", "s": [2]}],
                "gulf": [{"channel": "energy", "t": "Fuel supply could tighten.", "s": [1]}], "investors": [{"t": "Insurers may raise premiums.", "s": [2]}],
                "policy": [], "overrated": [], "underrated": [], "watch": ["Whether strikes resume."], "questions": ["Who fired?"]}), "m"
        return json.dumps({"points": [
            {"t": f"Officials in {place} said a strike hit {TARGETS[place]} 1.", "why": "This could disrupt supply.", "s": [1]},
            {"t": f"A second {place} {TARGETS[place]} burned after a strike.", "why": "Prices rose.", "s": [2]},
            {"t": f"A strike hit the third {place} {TARGETS[place]}, killing 999.", "why": "It could raise insurance costs.", "s": [3]}]}), "m"


def test_sections_are_checked_repaired_and_assembled(tmp_path):
    store(tmp_path)
    model = Model()
    assert deep.write_brief(tmp_path, model, NOW, set()) == "written"
    saved = json.loads((tmp_path / "ai-brief.json").read_text())
    brief = saved["brief"]
    assert (saved["version"], brief["depth"], brief["date"]) == (2, "deep", "2026-12-23")
    assert len(brief["sections"]) == 5 and model.repairs == 5
    text = json.dumps(brief)
    assert "999" not in text and "77" not in text
    points = brief["sections"][0]["points"]
    assert points[0]["why"] and "why" not in points[1]           # an unconditional reading is dropped, the fact stays
    assert all(0 <= s < len(brief["sources"]) for section in brief["sections"] for p in section["points"] for s in p["s"])
    assert [j["conf"] for j in brief["keyJudgments"]] == ["moderate", "low"]
    assert without_repeats(brief) == brief                        # publishing leaves the analysis in place
    assert deep.write_brief(tmp_path, model, NOW + timedelta(hours=2), set()) == "fresh"


def test_sections_cannot_use_the_time_kept_for_the_overview(tmp_path):
    store(tmp_path)

    class Timed(Model):
        deadline, seen = 1980.0, []

        def complete(self, prompt, max_tokens, task, unlike=""):
            self.seen.append(("overview" if "You are the editor" in prompt else "section", self.deadline))
            return super().complete(prompt, max_tokens, task)

    model = Timed()
    deep.write_brief(tmp_path, model, NOW, set())
    held = 1980.0 - deep.OVERVIEW_SECONDS - 2 * deep.CHECK_SECONDS
    assert model.seen[0] == ("section", 1980.0) and ("section", held) in model.seen
    assert {limit for kind, limit in model.seen if kind == "overview"} == {1980.0 - deep.CHECK_SECONDS}


def test_only_a_brief_that_got_no_reply_at_all_says_so(tmp_path):
    store(tmp_path)
    for later, expected in ((deep.NoReply("HTTP 402"), True), (deep.DraftError("bad reply"), False), (KeyError("x"), False)):
        model, errors = Model(), [deep.NoReply("HTTP 402")]

        def complete(*args, **kwargs):
            raise errors.pop() if errors else later
        model.complete = complete
        with pytest.raises(deep.DraftError) as raised:
            deep.write_brief(tmp_path, model, NOW, set())
        assert isinstance(raised.value, deep.NoReply) is expected


def test_a_weak_overview_keeps_the_previous_brief(tmp_path):
    store(tmp_path)
    (tmp_path / "feed.json").write_text(json.dumps({"items": [report(1, "iran", "Tehran"), report(2, "iran", "Tehran")]}))
    with pytest.raises(DraftError, match="checked points"):
        deep.write_brief(tmp_path, Model(), NOW, set())
    assert not (tmp_path / "ai-brief.json").exists()


def test_an_ungrounded_title_falls_back_to_a_real_headline(tmp_path):
    store(tmp_path)
    deep.write_brief(tmp_path, Model(title="Zanzibar falls to 500 raiders"), NOW, set())
    assert json.loads((tmp_path / "ai-brief.json").read_text())["brief"]["title"].startswith("Strike number")


def test_checks_name_the_fault():
    rows = [{"title": "Houthis claim attack on Jazan port", "note": "", "publisher": "Reuters", "state": False}]
    assert deep.problems("The Houthis hit Jazan port.", [0], rows) == ["the reports are claims or denials, but the line states them as fact"]
    assert not deep.problems("The Houthis claimed an attack on Jazan port.", [0], rows)
    assert "numbers" in deep.problems("The Houthis claimed 40 attacks on Jazan port.", [0], rows)[0]
    assert "Zanzibar" in deep.problems("The Houthis claimed an attack near Zanzibar.", [0], rows)[0]
    assert deep.why_problems("Prices rose.", [0], rows) == ["analysis must be conditional (could, may, likely, if)"]


def test_due_times():
    deep_doc = lambda made, day: {"generatedAt": iso(made), "brief": {"depth": "deep", "date": day}}
    morning = datetime(2026, 12, 23, 1, 5, tzinfo=timezone.utc)   # 05:05 in Dubai
    assert deep.due(deep_doc(morning - timedelta(hours=11), "2026-12-22"), morning, False)
    assert not deep.due(deep_doc(morning - timedelta(hours=9), "2026-12-22"), morning - timedelta(hours=1), False)
    assert not deep.due(deep_doc(morning, "2026-12-23"), morning + timedelta(hours=8), False)
    assert not deep.due(deep_doc(morning, "2026-12-23"), morning + timedelta(hours=12), False)   # no rewrite by the clock
    assert deep.due(deep_doc(morning, "2026-12-23"), morning + timedelta(hours=9), False, reversed_=True)
    assert deep.due({"generatedAt": iso(morning - timedelta(hours=2)), "brief": {"date": "2026-12-23"}}, morning, False)
    # A scenario that moves into another likelihood band redoes today's brief, after the hour's retry wait.
    written = dict(deep_doc(morning, "2026-12-23"), scenarioBands={"iran:base": "roughly even chance"})
    assert not deep.due(written, morning + timedelta(hours=2), False, {"iran:base": "roughly even chance"})
    assert deep.due(written, morning + timedelta(hours=2), False, {"iran:base": "likely"})
    assert not deep.due(written, morning + timedelta(minutes=30), False, {"iran:base": "likely"})
    assert deep.scenario_bands({"cols": {"scenarios": [["iran", {"cases": [{"id": "base", "prob": 58}]}]]}}) == {"iran:base": "likely"}


def test_a_wrong_likelihood_word_redoes_the_brief():
    deep_doc = lambda made, day: {"generatedAt": iso(made), "brief": {"depth": "deep", "date": day}}
    morning = datetime(2026, 12, 23, 1, 5, tzinfo=timezone.utc)
    rows = [["iran", {"cases": [{"id": "base", "name": "Armed stalemate", "prob": 51}]}]]
    written = dict(deep_doc(morning, "2026-12-23"), scenarioBands={"iran:base": "roughly even chance"})
    written["brief"]["keyJudgments"] = [{"t": "Strikes make an armed stalemate likely at 51 per cent."}]
    later = morning + timedelta(hours=2)
    assert deep.due(written, later, False, {"iran:base": "roughly even chance"}, rows)
    written["brief"]["keyJudgments"] = [{"t": "An armed stalemate has a roughly even chance at 51 per cent."}]
    assert not deep.due(written, later, False, {"iran:base": "roughly even chance"}, rows)


def test_suspected_attackers_are_not_stated_as_settled():
    rows = [{"title": "Tanker struck by unknown projectile off Basra", "note": "Experts say Iran is likely behind it.", "publisher": "Reuters", "state": False}]
    stated = deep.problems("Iranian forces are attacking tankers off Basra.", [0], rows)
    assert any("suspected" in p for p in stated)
    assert not deep.problems("Experts said Iran was likely behind the attack on a tanker off Basra.", [0], rows)


MINE_REPORTS = [
    {"title": "Two tankers hit by naval mines in Hormuz", "note": "", "publisher": "Shafaq News", "state": False},
    {"title": "Two oil tankers hit mines near Khasab", "note": "The IRGC Navy said two tankers struck naval mines.", "publisher": "Mehr News", "state": True}]


def test_a_mine_as_the_cause_must_name_who_claims_it():
    fault = lambda text: any("mine as the cause" in p for p in deep.problems(text, [0, 1], MINE_REPORTS))
    assert fault("Two tankers struck naval mines in the Strait of Hormuz.")
    assert fault("Continued mine strikes in Hormuz could raise premiums.")
    assert fault("Two tankers, reported as gas carriers, caught fire after striking naval mines in the strait.")
    assert fault("The previous period primarily recorded naval mine incidents in the Strait of Hormuz.")
    assert not fault("Iran says two tankers struck naval mines in the Strait of Hormuz.")
    assert not fault("The IRGC Navy said two tankers struck naval mines in the Strait of Hormuz.")
    assert not fault("Two tankers caught fire near Khasab.")


def test_a_failed_second_try_keeps_the_first_overview():
    points = [{"t": "Strikes hit depots.", "why": "It could raise costs.", "sources": MINE_REPORTS, "section": "x"}]
    reply = {"title": "Strikes hit depots", "titleS": [1], "bottomLine": "Strikes hit depots.", "bottomS": [1], "onePara": "Strikes hit depots.", "oneS": [1]}
    answers = iter([(json.dumps(reply), "m"), deep.DraftError("no time left"), ("not json", "m"), (json.dumps(reply), "m")])

    class Editor:
        def complete(self, prompt, max_tokens, task, unlike=""):
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer
    context = {"scenarios": [], "previousBrief": {}, "upcoming": []}
    for _ in range(2):   # good then failed, then failed and good
        assert deep.synthesise(Editor(), points, context, [])[0]["onePara"][0] == "Strikes hit depots."


def test_the_overview_is_held_to_the_same_rule():
    points = [{"t": "The IRGC Navy said two tankers struck naval mines.", "why": "It could raise premiums.", "sources": MINE_REPORTS, "section": "x"}]
    reply = {"title": "Mine strikes hit tankers in Hormuz", "titleS": [1], "bottomLine": "Two tankers struck naval mines in the strait.", "bottomS": [1],
             "change": "Nothing else changed.", "changeS": [1], "onePara": "Iran says two tankers struck naval mines in the strait.", "oneS": [1]}

    class Editor:
        def complete(self, prompt, max_tokens, task, unlike=""):
            return json.dumps(reply), "m"
    result, _ = deep.synthesise(Editor(), points, {"scenarios": [], "previousBrief": {}, "upcoming": []}, [])
    assert result["title"][0] == "" and result["bottomLine"][0] == ""
    assert result["onePara"][0].startswith("Iran says")


def test_an_uncited_agency_is_not_credited():
    assert any("Reuters" in p for p in deep.problems("Reuters reported a fire near Khasab.", [0], MINE_REPORTS))


def test_a_point_links_all_five_of_its_sources():
    points = [{"t": f"Point {i}.", "why": "", "section": deep.SECTIONS[0][0],
               "sources": [{"title": f"Story {i} {n}", "url": f"https://example.org/{i}/{n}", "publisher": "P"} for n in range(5)]} for i in range(2)]
    empty = {k: ("", []) for k in ("title", "bottomLine", "change", "onePara")} | {
        k: [] for k in ("keyJudgments", "gulf", "investors", "policy", "overrated", "underrated", "watch", "questions")}
    assert len(deep.assemble(points, empty, [], "2026-12-23")["sections"][0]["points"][0]["s"]) == 5


def test_fujairah_is_a_key_number_for_comparison_and_never_a_report(tmp_path):
    ports = {"fujairah": {"through": "2026-12-22", "current": 1404475, "prior": 2909254, "loadings": 7},
             "oilOut": {"through": "2026-12-22", "current": 1128837, "tankers": 11}}
    write = lambda: (tmp_path / "portwatch.json").write_text(json.dumps(ports), encoding="utf8")
    write()
    numbers, reports = deep.figures(tmp_path, NOW)
    assert reports == [] and [(n["label"], n["value"]) for n in numbers] == [("Crude loaded at Fujairah, estimate", "1.4m barrels a day")]
    assert numbers[0]["change"] == ("2.9m the week before, to 22 Dec. For comparison, 1.1 million barrels a day found to have left "
                                    "through Hormuz, a low estimate")
    ports["oilOut"]["through"] = "2026-12-10"
    write()
    assert "Hormuz" not in deep.figures(tmp_path, NOW)[0][0]["change"]
    ports["fujairah"]["through"] = "2026-12-10"
    write()
    assert deep.figures(tmp_path, NOW)[0] == []


def test_the_wider_hormuz_count_stands_alone(tmp_path):
    ports = {"ok": True, "through": "2026-12-20", "rows": [{"name": "Strait of Hormuz", "current": 26, "prior": 27, "usual": 599, "usualYear": 2025}],
             "crossings": {"source": "hormuz.data-tracking.net", "url": "https://hormuz.data-tracking.net/", "through": "2026-12-22",
                           "current": 162, "prior": 208}}
    (tmp_path / "portwatch.json").write_text(json.dumps(ports), encoding="utf8")
    portwatch, wider = deep.figures(tmp_path, NOW)[1]
    assert (portwatch["publisher"], wider["publisher"]) == ("IMF PortWatch", "hormuz.data-tracking.net")
    assert "162" not in portwatch["title"] and "small vessels" in wider["title"]
    both = [portwatch, wider]
    fault = lambda text, refs: deep.problems(text, refs, both, deep.WORLD)
    # Alone, each count can be reported, and the wider one with its date.
    assert not fault("PortWatch recorded 26 transits of Hormuz in the week to 20 December, against 27 the week before.", [0])
    assert not fault("An independent tracker found 162 crossings of Hormuz in the week to 22 December, small vessels included.", [1])
    # Set against PortWatch, a share or an average, the wider one is refused whichever reports are cited.
    for text in ("Traffic through Hormuz rose from 26 to 162 ships.", "IMF PortWatch counted 162 crossings of Hormuz.",
                 "Hormuz carried 162 ships against 599 a week in 2025.", "Hormuz saw 162 crossings, 4% of the 2025 average."):
        assert fault(text, [0, 1]) and fault(text, [0]) and fault(text, [1]), text
    for text in ("A tracker that sees more ships puts Hormuz traffic at 4% of the 2025 average.", "Hormuz saw 162 crossings, far below last year's level.",
                 "Hormuz saw 162 crossings, so most ships cross with transponders off."):
        assert deep.mixes_hormuz_counts(text, both), text
    # Other news in the same line keeps its own percentages.
    assert not deep.mixes_hormuz_counts("Brent rose 3% to $92. Separately, a tracker found 162 crossings of Hormuz, small vessels included.", both)
    assert not deep.mixes_hormuz_counts("The IMF cut its forecast. A tracker found 162 crossings of Hormuz.", both)
    # The overview rests on points, not reports, and the mark goes with them.
    assert deep.wider_count([{"title": "x"}, wider]) == {"wider": wider["wider"]} and deep.wider_count([portwatch]) == {}


def test_a_level_older_than_three_days_is_not_given_to_the_model():
    rows = {"hormuz": {"level": 4, "assessedAt": "2026-12-23T02:00:00Z"}, "nile": {"level": 2, "assessedAt": "2026-12-19T02:00:00Z"}}
    desk = {"cols": {"snapshot": [["latest", {"theatres": rows, "levelsAssessedAt": "2026-12-23T02:00:00Z"}]]}}
    assert deep.desk_state(desk, NOW)["levels"] == {"hormuz": 4}


def test_judgment_and_watch_references_follow_all_points_after_deduplication():
    sources = [{"title": f"Report {n}", "url": f"https://example.org/{n}", "publisher": "P"} for n in range(6)]
    points = [{"section": deep.SECTIONS[0][0], "t": f"Item {i}", "sources": rows}
              for i, rows in enumerate([sources[:4], sources[3:]])]
    overview = {k: ("", []) for k in ("title", "bottomLine", "onePara", "change")}
    overview.update(keyJudgments=[dict(t="View", why="Reason", conf="low", flip="Reversal", refs=[0, 1])],
                    gulf=[], investors=[], policy=[], overrated=[], underrated=[], watch=["Watch"], questions=["Why?"],
                    watchRefs=[[1]], questionsRefs=[[0]], investorsRefs=[[1]])
    overview["investors"] = ["Investors could delay pricing until the announcement."]
    brief = deep.assemble(points, overview, [], "2026-12-26")
    k = brief["keyJudgments"][0]
    assert len(k["s"]) == 6 and len(k["evidence"]) == 2
    assert brief["watchRefs"][0] == k["evidence"][1]["s"]
    assert brief["questionsRefs"][0] == k["evidence"][0]["s"]
    assert brief["leadRefs"] == k["s"]
    assert brief["implicationRefs"]["investors"] == [k["evidence"][1]["s"]]


def test_market_reports_use_the_actual_tick_and_instrument(tmp_path):
    observed = NOW - timedelta(minutes=21)
    quote = {"at": observed.timestamp(), "price": 90.1, "symbol": "BZG27.NYM", "contract": "Feb 2027"}
    path = tmp_path / "market-quotes.json"
    path.write_text(json.dumps({"BZ": quote}))
    numbers, reports = deep.figures(tmp_path, NOW)
    assert reports[0]["time"] == iso(observed)
    assert reports[0]["url"] == numbers[0]["url"] == "https://finance.yahoo.com/quote/BZG27.NYM/"
    assert "Feb 2027" in reports[0]["title"]
    assert "change unavailable" in numbers[0]["change"] and "07:39 Dubai" in numbers[0]["change"]
    for bad in ({"at": NOW.timestamp() + 1}, {"at": NOW.timestamp() - 3601}, {"retained": True},
                {"price": True}, {"symbol": "GC=F"}, {"contract": "Mar 2027"}):
        path.write_text(json.dumps({"BZ": {**quote, **bad}}))
        assert deep.figures(tmp_path, NOW) == ([], [])


def test_market_reports_require_attributed_consecutive_closes(tmp_path):
    url = "https://finance.yahoo.com/quote/%5ETASI.SR/history/"
    prior_url = "https://www.mubasher.info/markets/TDWL/"
    prices = [["2026-12-21", 9900, "Mubasher", prior_url], ["2026-12-22", 9876, "Yahoo Finance", url]]
    good = {"id": "tasi", "date": "2026-12-22", "name": "TASI", "url": "https://example.com/legacy",
            "closeUrl": url, "closeSource": "Yahoo Finance", "closeStatus": "closed", "closeCheckedAt": iso(NOW),
            "previousDate": "2026-12-21", "previousClose": 9900, "previousSource": "Mubasher",
            "previousCheckedAt": iso(NOW), "previousUrl": prior_url, "verifiedCloses": prices,
            "value": 9876, "spark": [["2026-12-22", 9876]], "chgSinceWar": 55}

    def figures(indices):
        desk = {"cols": {"markets": [["gulf", {"indices": indices}]]}}
        (tmp_path / "desk.json").write_text(json.dumps(desk))
        return deep.figures(tmp_path, NOW)

    numbers, reports = figures([good])
    assert len(numbers) == len(reports) == 1
    assert numbers[0]["value"] == "9,876.00" and "down 0.24%" in numbers[0]["change"]
    assert reports[0]["publisher"] == "Yahoo Finance" and "55" not in reports[0]["title"]
    assert reports[0]["url"] == numbers[0]["url"] == url
    assert figures([good, good]) == ([], [])
    bad = [{"date": "2026-12-24"}, {"retained": True}, {"status": "unavailable"}, {"chg1d": 99},
           {"spark": [["2026-12-22", -10]]}, {"verifiedCloses": [*prices, prices[0]]},
           {"verifiedCloses": [prices[1]]}, {"verifiedCloses": [None]}, {"closeStatus": "unverified"},
           {"closeUrl": prior_url}, {"closeSource": "Mubasher"}, {"previousDate": "2026-12-20"},
           {"previousClose": True}, {"closeCheckedAt": iso(NOW + timedelta(minutes=1))},
           {"previousCheckedAt": "unparseable"}, {"verifiedCloses": prices + [["2027-01-01", 99, "Mubasher", prior_url]]}]
    for item in bad:
        assert figures([{**good, **item}]) == ([], []), item
