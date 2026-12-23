from datetime import datetime, timezone

import brief_fallback as bf

NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)      # 10:00 Dubai


def desk(*dates):
    return {"cols": {"briefs": [[d, {"date": d, "title": "Desk brief"}] for d in dates]}}


def ai(date="2026-12-21", model="google/gemini-flash-latest", made="2026-12-21T02:00:00Z", **brief):
    return {"version": 2, "model": model, "generatedAt": made,
            "brief": {"date": date, "title": "Daily brief", "bottomLine": "Point.", "sections": [], **brief}}


def test_fills_a_missing_day_with_the_model_brief():
    d = desk("2026-12-19", "2026-12-18")
    assert bf.fill(d, ai(), NOW) == "2026-12-21"
    day, edition = d["cols"]["briefs"][0]
    assert day == "2026-12-21" and edition["aiModel"].startswith("google/")
    assert edition["title"] == "AI daily brief" and edition["automatedNote"].startswith("AI daily brief:")
    assert [r[0] for r in d["cols"]["briefs"]] == ["2026-12-21", "2026-12-19", "2026-12-18"]
    assert bf.fill(d, ai(), NOW) is None                      # the same draft is not added twice
    assert bf.fill(d, ai(made="2026-12-21T05:00:00Z", title="Tanker strikes spread"), NOW) == "2026-12-21"
    assert [r[0] for r in d["cols"]["briefs"]] == ["2026-12-21", "2026-12-19", "2026-12-18"]
    assert d["cols"]["briefs"][0][1]["title"] == "Tanker strikes spread"   # newer draft replaced the earlier one


def test_replaces_a_brief_written_elsewhere():
    d = desk("2026-12-21", "2026-12-19")
    assert bf.fill(d, ai(), NOW) == "2026-12-21"
    assert [r[0] for r in d["cols"]["briefs"]] == ["2026-12-21", "2026-12-19"]
    assert d["cols"]["briefs"][0][1]["aiModel"].startswith("google/")
    assert d["cols"]["briefs"][1][1]["title"] == "Desk brief"            # earlier days are left alone


def test_publishes_as_soon_as_a_draft_for_today_exists():
    early = datetime(2026, 12, 21, 2, 30, tzinfo=timezone.utc)           # 06:30 Dubai
    assert bf.fill(desk(), ai(made="2026-12-21T01:00:00Z"), early) == "2026-12-21"


def test_rejects_wrong_day_stale_source_only_or_held():
    assert bf.fill(desk(), ai(date="2026-12-20"), NOW) is None
    assert bf.fill(desk(), ai(made="2026-12-20T06:00:00Z"), NOW) is None
    assert bf.fill(desk(), ai(model=""), NOW) is None
    held = lambda value, holds: "https://held.example/a" in str(value)
    draft = ai(sources=[{"t": "x", "url": "https://held.example/a"}])
    assert bf.fill(desk(), draft, NOW, frozenset({"https://held.example/a"}), held) is None


def test_tidies_an_earlier_automated_edition_in_place():
    point = {"t": "Brent rose to $90.53 a barrel as tanker attacks spread.", "s": [3, 4]}
    repeat = {"t": "Brent crude climbed to $90.53 per barrel on supply worries.", "s": [3, 4]}
    old = {"date": "2026-12-21", "title": "Daily brief (automated draft)", "bottomLine": "Attacks spread.",
           "sections": [{"h": "Shipping and energy", "points": [point]}, {"h": "Markets", "points": [repeat]}],
           "onePara": "Attacks spread. Attacks spread.", "aiModel": "m", "generatedAt": "2026-12-21T05:00:00Z",
           "automatedNote": "old note"}
    d = {"cols": {"briefs": [["2026-12-21", old]]}}
    assert bf.fill(d, ai(made="2026-12-21T05:00:00Z"), NOW) == "2026-12-21"
    edition = d["cols"]["briefs"][0][1]
    assert edition["title"] == "AI daily brief" and [s["h"] for s in edition["sections"]] == ["Shipping and energy"]
    assert edition["onePara"] == "Attacks spread."
    assert bf.fill(d, ai(made="2026-12-21T05:00:00Z"), NOW) is None        # nothing left to tidy


def test_sources_keep_the_theatre_they_had_when_published():
    sources = [{"t": "a", "url": "https://x/1"}, {"t": "b", "url": "https://x/2", "th": "iran"}, {"t": "c", "url": "https://x/3"}]
    out = bf.stamp_theatres(sources, {"https://x/1": "hormuz", "https://x/2": "iraq"})
    assert [s.get("th") for s in out] == ["hormuz", "iran", None]
    d = desk("2026-12-19")
    assert bf.fill(d, ai(sources=sources), NOW, theatres={"https://x/1": "hormuz"}) == "2026-12-21"
    assert d["cols"]["briefs"][0][1]["sources"][0]["th"] == "hormuz"
