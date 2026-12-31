"""What counts as a step in a story, and what only repeats it."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import claims as C
import fetch_feeds as F
import key_events as K
import news_index as N

ROOT = Path(__file__).resolve().parents[1]


def rows(*titles):
    start = datetime(2026, 12, 20, tzinfo=timezone.utc)
    return [{"title": t, "t": (start + timedelta(hours=i)).isoformat().replace("+00:00", "Z"), "url": f"https://e.test/{i}", "source": f"Paper {i}", "label": "wire"}
            for i, t in enumerate(titles)]


def added(*titles, headline=""):
    return [(i, label) for i, kind, label in K.developments(rows(*titles), headline) if kind != "first"]


def test_diplomacy_and_politics_move_a_story():
    assert added("Oil tanker attacked off Basra", "Tanker attacked near Iraq's Basra port", "Iraq to send delegation to Iran over tanker attack",
                 "Iraqi delegation arrives in Tehran", "Iraq and Iran agree to joint patrols after tanker attack") == [
        (2, "Envoys sent"), (3, "Arrival"), (4, "Agreement")]


def test_a_late_report_of_an_earlier_step_is_not_new():
    assert added("Trump and Eisenkot to discuss Iran", "Eisenkot meets Trump in Florida", "Eisenkot arrives at Mar-a-Lago for meeting with Trump") == [(1, "Talks held")]


def test_a_toll_moves_a_story_only_when_it_rises():
    assert added("Israeli strike kills 3 in Gaza", "Three killed in Israeli strike on Gaza", "Israeli strikes kill five in Gaza", "Israeli strike kills 4 in Gaza") == [(2, "deaths 3 to 5")]
    assert added("Israeli strike kills peacekeepers", "UN probe urged into Israeli fire that killed four peacekeepers") == []
    assert added("Hezbollah chief gives speech", "Hezbollah chief says 10,000 killed by Israel") == []


def test_a_repeat_a_condemnation_and_a_round_up_add_nothing():
    lead = "Drones hit oil tanker off Basra"
    for title in ("Oil tanker hit by drones off Iraq's Basra", "Saudi Arabia condemns drone attack on tanker off Basra", "Middle East latest: tanker hit off Basra, talks held in Doha",
                  "Why the tanker attack off Basra matters", "Iran could close Strait of Hormuz after tanker attack"):
        assert added(lead, title) == [], title


def test_what_did_not_happen_is_no_step():
    assert added("Eisenkot arrives for Trump meeting", "Trump didn't press for withdrawal from Syria, Eisenkot says") == []
    assert added("Trump and Eisenkot to discuss Iran", "Eisenkot to meet Trump in Florida") == []
    assert all(label != "Another attack" for _, label in added("Trump meets Eisenkot", "Trump has 'no immediate plan' for new strikes on Iran"))


def test_a_feared_attack_is_not_another_attack():
    lead = "Oil prices rise after Iran attack on tanker"
    for title in ("Oil Surge Weighs on Stocks, Renewed Iran Strike Risk, More", "Oil jumps on fears of new US strikes on Iran", "Oil climbs on threats of renewed US attacks"):
        assert all(label != "Another attack" for _, label in added(lead, title)), title
    assert "Another attack" in [label for _, label in added("Houthis strike power station in Jazan", "Houthis attack second power station in Jazan")]


def test_a_report_from_elsewhere_is_no_step_in_the_story():
    talks = "Trump, Israel's Eisenkot to meet for first time, with Iran and Gaza on agenda"
    assert added(talks, "Israeli Strikes Kill Six in Gaza Ahead of Eisenkot-Trump Talks", headline=talks) == []
    lebanon = "Israeli strike kills two in southern Lebanon"
    found = K.developments(rows("Israeli strike in central Gaza kills three", lebanon, "Israeli strike kills two in south Lebanon"), lebanon)
    assert found == [(1, "first", "First report")], "the story starts with its own first report"


def test_the_benchmark():
    hit = missed = wrong = 0
    for story in json.loads((ROOT / "tests/fixtures/key-events-benchmark.json").read_text())["stories"]:
        found = K.developments(story["reports"], story["headline"])
        steps, first = {i for i, kind, _ in found if kind != "first"}, {i for i, kind, _ in found if kind == "first"}
        for i, row in enumerate(story["reports"]):
            if i in first:      # shown, as "First report"
                continue
            hit += row.get("step") == "yes" and i in steps
            missed += row.get("step") == "yes" and i not in steps
            wrong += row.get("step", "no") == "no" and i in steps
    assert hit / (hit + missed) >= .78 and hit / (hit + wrong) >= .9, (hit, missed, wrong)


def test_the_timeline_names_each_step():
    members = rows("Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra, sources say", "Iran denies role in Basra tanker attack")
    marks = N.milestones(members, members[0]["title"])
    assert [marks[m["url"]] for m in members] == [("first", ""), ("confirmation", ""), ("development", "Denial")]


def test_a_figure_is_people_not_an_age_a_date_or_no_one():
    for title, told in {
        "No one killed in drone attack on Kuwait airport": {}, "Palestinian man, 34, killed in Israeli strike": {}, "Israeli strike kills 2-year-old girl in Gaza": {},
        "Drone hits two days after strike killed general": {}, "Thirty-five killed in strike on Sanaa": {"deaths": 35}, "Iran arrests 30, four killed": {"deaths": 4},
        "Twenty-nine police wounded as protests turn violent": {"injured": 29}, "Yemeni forces say nearly 1,000 Houthis killed": {"deaths": 1000},
        "1 Filipino killed, 2 others injured in port attack": {"deaths": 1, "injured": 2}, "Israel kills six more in Gaza as death toll reaches 74,968": {"deaths": 6},
    }.items():
        assert N.stated_counts(title) == told, title
    for title in ("Militia commander, 3 Iranians killed in Iraq", "Strike kills three Iranians and militia commander", "Strike kills nurse, 5 others", "Five soldiers and a child killed"):
        assert "deaths" not in N.stated_counts(title), f"{title}: the figure leaves someone out"
    assert N.stated_counts("Two hundred killed in quake") == {"deaths": 200}
    assert added("Three injured on tanker off Oman", "One killed, four injured in Oman tanker incident") == [(1, "Deaths: 1")], "first deaths before more injured"
    assert added("Dozens injured in Tel Aviv protests", "More than 40 police injured in Tel Aviv protests") == []
    assert added("Protests in Tel Aviv", "More than 40 police wounded in Tel Aviv protests", "43 police wounded in Tel Aviv protests") == [(1, "Injured: 40")]
    assert added("Nine killed in Gaza strike", "Gaza death toll rises to 74,956") == []


def test_a_toll_that_jumps_is_news():
    quake = "Earthquake kills 20 in western Iran"
    assert added(quake, "Iran earthquake kills at least 20", "Iran earthquake death toll rises to 300") == [(2, "deaths 20 to 300")]
    assert added("Quake kills 90 in Iran", "Iran quake death toll climbs to 2,000") == [(1, "deaths 90 to 2000")]
    assert added("Earthquake hits Iran", "Iran earthquake kills 2,000") == [(1, "Deaths: 2000")]
    assert C.role(quake, "Iran earthquake death toll rises to 40") == "carries", "a higher toll confirms the lower one"
    assert C.role(quake, "Strike kills 40 in Yemen") != "carries"
    assert added("Strike in Iraq kills three Iranians and militia commander", "Three Iranians killed in drone strike in Iraq") == [], "four were named already"
    assert added("Strike hits Taiz", "Strike kills 3 people and wounds 5 children in Taiz") == [(1, "Deaths: 3")]


def test_a_running_total_or_the_wounded_are_not_this_toll():
    taiz = "Children among 21 civilians killed in Houthi attacks on Yemen's Taiz"
    assert added(taiz, "Houthi attacks kill 214 civilians in Yemen's Taiz since August") == []
    assert added("Israeli strikes kill 104 in Gaza", "Gaza Death Toll Rises to 74,956 Since Start of Israeli Offensive") == []
    assert C.role("Strike on Taiz kills 21", "Taiz death toll rises to 214 this year") != "carries"
    assert added("Strike on Gaza tent kills child, 22 wounded", "Gaza tent strike kills 9") == [(1, "Deaths: 9")]
    assert N.named_dead("Blast kills officer, 3 injured") == 0
    assert N.stated_counts("Strikes kill 11 including three children and a woman") == {"deaths": 11}
    assert added("US accuses Iran of tanker attack", "Iran accused of attacking tanker") == [], "no second accuser is named"


def test_a_count_of_people_is_no_count_of_places():
    taiz = "Seven killed in Houthi drone strike on school in Yemen's Taiz"
    assert added(taiz, "Houthi drone strike reportedly kills seven at school in Yemeni city of Taiz") == []
    assert added(taiz, "Houthi drone strike on Taiz hits three school children, says ministry") == []
    assert added("Attack on school in Taiz", "Attacks force 40 schools to close in Taiz") == []
    assert added("Workers walk out at Yemen port", "Dock workers strike at 3 ports in Yemen") == []
    for strike in ("Dock workers' strike at 3 ports in Yemen", "Port staff hold strike at 3 ports in Yemen", "Port workers join strike at 3 ports in Yemen", "Port workers in Yemen strike at 3 ports"):
        assert added("Dock workers walk out at Yemen port of Aden", strike) == [], strike
    assert added("Teachers protest over pay at Baghdad school", "Teachers go on strike in 40 schools in Baghdad") == []
    assert added("Israeli strike hits hospital in Gaza", "Aid workers say Israeli strikes hit 3 hospitals in Gaza") == [(1, "3 sites reported hit")]
    assert added("US strikes Iran from base in Gulf", "US launches strikes on Iran from two bases in Gulf") == []
    assert added("Houthis claim attack on power station in Jazan", "Houthis claim attacks on 3 Saudi power stations in Jazan") == [(1, "3 sites reported hit")]


def test_a_total_for_a_week_is_not_this_toll():
    line = "IDF says it killed two terror operatives who crossed Yellow Line in northern Gaza"
    week = "IDF says it killed some 30 terror operatives in Gaza over past week, hit arms depots, tunnels"
    assert added(line, week) == []
    assert added(line, week, "IDF kills five terror operatives who crossed Yellow Line in northern Gaza") == [(2, "deaths 2 to 5")], "the week's total hides no rise"
    for total in ("over a week", "last week", "in a week", "in the past ten days"):
        assert added(line, f"IDF says it killed 30 terror operatives in Gaza {total}") == [], total


def test_a_total_for_a_period_never_gives_a_number():
    strike = "Israeli strike on Gaza tent kills two"
    for total in (
        "Gaza's largest hospital says 214 killed since August", "First responders say 57 killed in Gaza since truce", "Israeli strikes kill 104 in Gaza in deadliest week since truce",
        "57 killed in Gaza in first week since truce", "Ahead of Christmas, 57 killed in Gaza this week", "Israeli attacks kill ten Palestinians in Gaza since dawn",
        "Israeli attacks kill nine in Gaza in two weeks",
        "Israeli fire in Gaza kills six over past day, including a child", "Israeli strike on Gaza kills 40 in deadliest attack since truce",
    ):
        assert added(strike, total) == [], total
        assert added(strike, total, "Death toll in Israeli strike on Gaza tent rises to five") == [(2, "deaths 2 to 5")], f"{total} hides no rise"
        assert not any(char.isdigit() for _, label in added("Israeli strike hits Gaza tent", total) for char in label), total
    assert C.role("Israeli strike on Gaza tent kills 5", "Gaza death toll reaches 104 in deadliest week since truce") != "carries"
    assert added("Israeli strikes hit Gaza", "At least 57 Palestinians killed since Eisenkot took office", "Israeli strike in Gaza kills two") == [(2, "Deaths: 2")]


def test_a_toll_that_grows_over_hours_or_a_weekend_is_this_news():
    """Both were on the site and right: other outlets then gave the same figure for the same story."""
    assert added("Israeli drone strikes kill three in Gaza", "Israel kills eight Palestinians in Gaza in less than 24 hours", "Israeli strikes in Gaza kill 8 Palestinians") == [(1, "deaths 3 to 8")]
    assert added("Israeli forces kill 11 in Gaza", "Hamas slams Eisenkot after Israel kills 14 in Gaza over weekend") == [(1, "deaths 11 to 14")]


def test_a_first_report_or_a_ship_count_can_be_a_total_too():
    assert added("Israeli attacks kill ten in Gaza since dawn", "Israeli strike on Gaza school kills 12") == [(1, "Deaths: 12")]
    assert added("At least 57 Palestinians killed in Gaza since truce", "Israeli strike in Gaza kills six") == [(1, "Deaths: 6")]
    worst = "Israeli strike on Gaza school kills 40 in deadliest attack since truce"
    assert added(worst, "Israeli strike on Gaza school kills at least 30") == [], "the first report tells of one attack, so its toll stands"
    assert added(worst, "Israeli strike on Gaza school kills 40", "Death toll in Israeli strike on Gaza school rises to 52") == [(2, "deaths 40 to 52")]
    mine = "Oil tanker hit by mine in Strait of Hormuz"
    assert added(mine, "Iran has hit 12 tankers in Strait of Hormuz since August") == []
    assert added(mine, "Four oil tankers hit by naval mines in Strait of Hormuz since early Friday") == [(1, "4 ships affected")]
    assert added("Houthis attack Saudi power station", "Houthis have hit 14 Saudi power stations since August") == []


def test_a_total_can_say_that_this_attack_killed():
    dead = [(1, "Deaths reported")]
    assert added("Israeli strike hits Gaza school", "Israeli strike on Gaza school kills 40 in deadliest attack since truce") == dead
    assert added("Drone attack hits Kuwait port", "Drone attack on Kuwait port kills three ahead of Doha talks this week") == dead
    school = ("Israeli strike hits Gaza school", "Israeli attacks kill ten in Gaza since dawn", "Israeli strike on Gaza school kills six", "Death toll in Gaza school strike rises to 12")
    assert added(*school) == [*dead, (2, "Deaths: 6"), (3, "deaths 6 to 12")]


def test_only_what_is_denied_is_no_step():
    for first, then, label in (
        ("Gaza ceasefire plan announced", "Gaza ceasefire plan rejected by Hamas", "Rejection"), ("Officials meet in Baghdad", "Assassination attempt foiled in Baghdad", "Plot foiled"),
        ("OPEC weighs output plan", "OPEC output plan approved", "Decision or vote"), ("Sirens in Kuwait", "No casualties as Kuwait intercepts drones", "Drones intercepted"),
        ("Tanker hit off Oman", "Iran accused of attacking tanker off Oman", "Blame assigned"),
    ):
        assert added(first, then) == [(1, label)], then


def test_a_label_says_no_more_than_the_headline():
    def labels(title, first="Tension in the Gulf region", **row):
        return [label for _, label in added(first, title)]
    for title, wrong in {
        "Knesset to probe claims of Iran strike": "Claim of responsibility", "Iran dismisses claims of attack on Kuwait": "Claim of responsibility",
        "Iran to refer UAE to UN over official's claim on strikes": "Claim of responsibility", "Freshly-ousted Netanyahu attacks new government": "Resignation or removal",
        "Oil steadies with Trump-Eisenkot meet in focus": "Talks held", "Gaza death toll passes 70,000": "Decision or vote", "Iran closes in on nuclear deal": "Closure or disruption",
        "Saudi stock index closes lower": "Closure or disruption", "Ballistic missile lands near Kuwait City": "Arrival", "Basra official: tanker attacks not traced to Iraq": "Blame assigned",
        "Coalition rejects claims it ordered evacuation of schools": "Evacuation call", "Beirut blast arrests are a test Lebanon can't fail": "Arrests or seizure",
        "Lebanon charges 50 over blast, Hezbollah not blamed": "Blame assigned", "Ship accused of trying to breach Hormuz blockade seized": "Blame assigned",
        "Israeli gunfire kills woman in Gaza": "Clashes", "Stock market closes slightly lower": "Closure or disruption", "Nepal demands to probe attack": "Investigation",
        "PM challenges Hezbollah to seek referendum": "Account disputed", "Kuwait air defences responding to drones": "Drones intercepted",
        "Iran says no serious ceasefire talks with US under way": "Talks held", "Judge halts bid to expel refugees": "Expulsion",
    }.items():
        assert wrong not in labels(title), title
    assert labels("Iran shoots down second US drone over Hormuz", "Iran shoots down US drone over Hormuz") == ["Another interception"]
    assert labels("Coalition targets Houthi assets, takes action against three vessels", "Coalition strikes ship at Houthi port") == []
    assert labels("Iran dismisses claims of attack on Kuwait") == ["Denial"]
    ships = "Tanker catches fire in Strait of Hormuz"
    assert labels("Two more tankers hit mines in Strait of Hormuz", ships) == ["Another incident"]
    assert labels("Drones hit second tanker in Strait of Hormuz", ships) == ["Another attack"]


def test_the_same_second_incident_told_twice_is_one_step():
    members = rows("Tanker explodes in Strait of Hormuz", "Two more tankers explode in Strait of Hormuz", "2 more oil tankers rocked by explosions in Hormuz")
    members[2]["t"] = "2026-12-20T01:11:00Z"
    assert [i for i, kind, _ in K.developments(members) if kind != "first"] == [1]
    members[2]["t"] = "2026-12-20T14:00:00Z"
    assert [i for i, kind, _ in K.developments(members) if kind != "first"] == [1, 2]
    assert added("Tanker explodes in Hormuz", "Two more tankers explode in Hormuz", "Three more tankers catch fire in Hormuz") == [(1, "Another incident"), (2, "Another incident")]


def test_a_new_accuser_is_a_step_and_a_suspected_attacker_is_not_yet_blame():
    assert added("Suspected US strike kills militia commander in Iraq", "Kataib Hezbollah blames US, Israel for strike in Iraq", "Iran accuses US of strike in Iraq") == [
        (1, "Blame assigned"), (2, "Blame assigned")]


def test_the_same_news_in_other_words_is_no_step():
    assert added("Saudi forces down missile as Houthis claim hits on energy sites", "Saudi-led coalition intercepts Houthi missile as group claims attacks on energy sites") == []
    assert added("Iran attacks Qatari LNG carrier, Qatar says", "Qatar accuses Iran of attack on LNG carrier") == []
    assert added("Iran fires missiles at Israel", "Israel intercepts Iranian missiles") == [(1, "Missile intercepted")], "another side acts"
    assert added("Kataib Hezbollah blames US for Iraq strike", "Iran blames US for Iraq strike") == [(1, "Blame assigned")], "another side accuses"
    assert added("Jordan sentences nine over church attack", "Jordan executes nine over church attack") == [(1, "Execution")], "an act counts, however short the headline"


def test_other_kinds_of_step():
    for first, then, label in (
        ("Jordan sentences nine over church attack", "Jordan executes nine over church attack", "Execution"), ("Truce agreed in Gaza", "Gaza ceasefire takes effect", "Truce or pause"),
        ("Houthi drone hits Jeddah plant", "Saudi Arabia intercepts Houthi missile over Jeddah", "Missile intercepted"), ("Iran and Australia in row", "Australia expels Iranian ambassador", "Expulsion"),
        ("Houthis strike power station in Jazan", "Houthis attack second power station in Jazan", "Another attack"),
        ("Houthis strike power station in Jazan", "Houthis claim attacks on 3 power stations in Jazan", "3 sites reported hit"),
    ):
        assert added(first, then) == [(1, label)], then


def test_one_speaker_is_not_two_events():
    assert added("Strike in Iraq hits car", "IRGC says four Iranians killed in Iraq strike, vows 'harsh' response to US") == [(1, "Deaths: 4")]
    assert added("Israeli strike hits Gaza", "Israeli strike kills 4 in Gaza; Houthis threaten Saudi ports") == [(1, "Deaths: 4")]


def test_the_timeline_starts_at_the_event_and_stays_short():
    lebanon = "Israeli strike kills two in southern Lebanon"
    members = rows("Israeli strike in central Gaza kills three", lebanon)
    assert [kind for kind, _ in N.milestones(members, lebanon).values()] == ["update", "first"]
    long = rows("Strike hits Sanaa", *(f"Strike on Sanaa kills {n}" for n in range(3, 15)))
    timeline = N.milestone_timeline({"title": long[0]["title"], "timeline": []}, long)
    assert len(timeline) == N.MAX_TIMELINE and timeline[0]["kind"] == "first" and timeline[-1]["delta"] == "deaths 13 to 14"
    fixed = rows("Strike hits Sanaa", "Correction: strike on Sanaa killed five")
    assert N.milestones(fixed)[fixed[1]["url"]] == ("correction", "Deaths: 5")


def test_a_story_that_is_only_repeated_sinks():
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    def story(titles, hours, theatre, key):
        return {"members": [{"title": t, "t": (now - timedelta(hours=h)).isoformat().replace("+00:00", "Z"), "_ts": now - timedelta(hours=h), "url": f"https://{key}.test/{h}",
                             "source": f"{key} {h}", "label": "wire", "grade": "A1", "severity": 4, "theatre": theatre, "tag": "Security", "eventKey": key, "countries": ["IQ"]}
                            for t, h in zip(titles, hours)], "identity": None}
    repeated = story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra", "Oil tanker attacked near Basra"], [20, 10, 1], "gulf", "a")
    moving = story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra", "Attack on oil tanker off Basra kills two"], [20, 10, 1], "gulf", "b")
    a, b = (F.build_events([c], now)[0] for c in (repeated, moving))
    assert a["newFactAt"] < b["newFactAt"] and a["score"] < b["score"]
    denied = F.build_events([story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra", "Iran denies role in Basra tanker attack"], [20, 10, 1], "gulf", "g")], now)[0]
    assert denied["newFactAt"] == b["newFactAt"], "a denial is a step, though it adds no newsroom to the count"
    day = story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra"], [20, 2], "gulf", "c")
    older = story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra"], [60, 2], "gulf", "d")
    a, b = (F.build_events([c], now)[0] for c in (day, older))
    assert a["score"] > 2 * b["score"], "a two-day-old event cannot regain its rank from a repeat"
    later = story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra"], [20, 1], "gulf", "j")
    assert F.build_events([later], now)[0]["score"] == a["score"]
    feature, report = (F.build_events([story([t], [5], "gulf", k)], now)[0] for t, k in (("The 12 hours of terror on a tanker off Basra", "e"), ("Oil tanker attacked off Basra", "f")))
    assert feature["score"] < report["score"], "an article with no news in it is not fresh news"


def test_an_odd_date_does_not_stop_the_run():
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    for t in ("2026-12-20T10:00:00", "2026-12-20", "Sun, 20 Dec 2026 10:00:00 GMT", ""):
        assert K.developments([{"title": "Oil tanker attacked off Basra", "t": t}, {"title": "Another tanker attacked off Basra", "t": t}])
        row = {"title": "Oil tanker attacked off Basra", "t": t, "_ts": now - timedelta(hours=9), "url": "https://e.test/1", "source": "Paper", "label": "wire", "grade": "A1", "severity": 4,
               "theatre": "gulf", "tag": "Security", "eventKey": "x", "countries": ["IQ"]}
        assert F.build_events([{"members": [row], "identity": None}], now)


def test_distinct_targets_do_not_refresh_or_corroborate_a_claim():
    lead = "Iran-backed Iraqi militia says it struck U.S. base in Kuwait"
    first = "Kataib Hezbollah claims US base attack in Kuwait"
    repeat = "Kataib Hezbollah Claims Attack On US Base In Kuwait"
    threat = "Iraqi pro-Iran militia Kataeb Hezbollah threatens US embassy, Washington-backed prime minister"
    reports = rows(first, repeat, threat)
    assert added(first, repeat, threat, headline=lead) == []
    assert F.new_fact_at(reports, lead) == reports[0]["t"]
    assert C.role(lead, threat) == "related"
    assert not C.tells(lead, threat, threat)
    for report in reports:
        report.update(story="shared", countries=["IQ"], theatre="iraq", entities=["Kataib Hezbollah"])
    F.cluster_events(reports)
    assert reports[0]["eventKey"] == reports[1]["eventKey"] != reports[2]["eventKey"]
    assert added(first, "Kataib Hezbollah threatens another strike on US base in Kuwait", headline=lead) == [(1, "Warning or threat")]
    assert not F.conflict(first, "US embassy says attack hit American base in Kuwait")
    assert not K.steps("Iran claims US attacked base in Kuwait").get("claimed")
    assert "claimed" not in K.steps("Police probe claims US base attack was staged")
    assert "claimed" not in K.steps("Iran claims US base attack killed 2 people")
    assert "claimed" not in K.steps("Police probe claims US base attack in Kuwait")
    assert "claimed" in K.steps(first)


def test_early_consequences_can_outrank_volume_and_secondary_mentions():
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)

    def ranked(count, severity, gulf=()):
        accounts = ["Residents describe the evacuation", "Officials report building damage",
                    "Classes cancelled", "Rescue teams arrive", "Local authorities close roads",
                    "Families take shelter", "Hospital treats survivors", "Debris blocks access"]
        members = [{"title": "Drone strike hits Taiz school after dawn as " + accounts[i].lower(), "summary": accounts[i], "_ts": now, "t": now.isoformat(),
                    "url": f"https://report{i}.example/story", "source": f"Publisher {i}", "label": "wire",
                    "grade": "B2", "severity": severity, "theatre": "redsea", "tag": "Conflict",
                    "eventKey": "school", "countries": ["YE", "SA"] if i in gulf else ["YE"]}
                   for i in range(count)]
        return F.build_events([{"members": members, "identity": None}], now)[0]

    early, covered = ranked(1, 5), ranked(5, 3)
    assert early["evidence"]["status"] == "reported"
    assert covered["evidence"]["independentCount"] == 5
    assert early["score"] > covered["score"] == ranked(8, 3)["score"]
    incidental = ranked(5, 3, (4,))
    assert "SA" in incidental["countries"] and incidental["score"] == covered["score"]
    assert ranked(5, 3, (3, 4))["material"]["kind"] == "gcc-security"


def test_slim_news_preserves_the_event_clock():
    at = "2026-12-21T00:00:00Z"
    doc = N.compact_index({"events": [{"key": "a", "newFactAt": at}], "items": ["x" * N.INDEX_BUDGET]})
    assert doc["details"] == "feed.json" and doc["events"][0]["newFactAt"] == at


def test_context_does_not_advance_a_story_or_hide_a_real_step():
    lead = "Israel strikes Lebanon"
    for title in (
        "Israeli strike targeting Hezbollah commander threatens “fragile” truce",
        "Airstrike threatens a fragile ceasefire",
        "Eisenkot at Cabinet Meeting: 'Judge Us by Actions – Not Words. We Thwart Threats'",
        "Report in Lebanon: IDF struck area evacuated in Nabi Sheet village",
        "Israel hit a village previously evacuated in Lebanon",
        "Israel strikes area evacuated earlier in Lebanon",
        "Israel hit an evacuated village in Lebanon",
        "Israel struck a previously evacuated village in Lebanon",
        "Egypt thwarted a threat to its people",
    ):
        assert not K.steps(title), title
        assert F.new_fact_at(rows(lead, title), lead) == rows(lead)[0]["t"], title

    for title, step in (
        ("Israel threatens to end truce", "threat"),
        ("Strike threatens truce, Israel threatens retaliation", "threat"),
        ("Police thwarted a bomb plot in Beirut", "foiled"),
        ("IDF evacuated area in Lebanon", "closed"),
        ("Beirut neighbourhood evacuated following strike", "closed"),
        ("Strike-hit area evacuated by emergency teams", "closed"),
        ("IDF hit an area evacuated earlier, airport shuts", "closed"),
    ):
        assert step in K.steps(title), title
