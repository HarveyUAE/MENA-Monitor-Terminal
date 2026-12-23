import copy
from datetime import datetime, timezone

import brief_odds as B

NOW = datetime(2026, 12, 23, 16, tzinfo=timezone.utc)


def scenarios(base=51, esc=33):
    return [["iran", {"history": [{"d": "2026-12-22", "p": {"base": 46, "esc": 38}}],
                      "cases": [{"id": "base", "name": "Armed stalemate", "prob": base},
                                {"id": "esc", "name": "Renewed full-scale war", "prob": esc}]}]]


def edition():
    return {"date": "2026-12-23", "sources": [{"t": "Armed stalemate 46%", "url": "https://x.example"}],
            "keyJudgments": [{"t": "An armed stalemate is a roughly even chance at 46 per cent.", "conf": "moderate", "s": [0]},
                             {"t": "Renewed full-scale war is unlikely at 38% while Brent fell 3%.", "conf": "low"},
                             {"t": "Brent fell 46% from its peak, a separate matter.", "conf": "low"}]}


def test_brief_odds_follow_the_scenarios():
    brief = edition()
    assert B.mismatches(brief, scenarios()) == ["Armed stalemate: brief says 46%, scenarios say 51%",
                                                "Renewed full-scale war: brief says 38%, scenarios say 33%"]
    assert B.sync_odds(brief, scenarios()) == 2
    texts = [k["t"] for k in brief["keyJudgments"]]
    assert texts[0] == "An armed stalemate is a roughly even chance at 51 per cent."
    assert texts[1] == "Renewed full-scale war is unlikely at 33% while Brent fell 3%."
    assert texts[2] == "Brent fell 46% from its peak, a separate matter."      # no case named: left alone
    assert brief["sources"][0]["t"] == "Armed stalemate 46%"                  # source titles are quoted, never edited
    assert B.mismatches(brief, scenarios()) == [] and B.sync_odds(brief, scenarios()) == 0


def test_likelihood_word_moves_with_the_band():
    brief = edition()
    B.sync_odds(brief, scenarios(base=58))
    assert brief["keyJudgments"][0]["t"] == "An armed stalemate is likely at 58 per cent."
    brief = edition()
    B.sync_odds(brief, scenarios(esc=47))
    assert brief["keyJudgments"][1]["t"] == "Renewed full-scale war is a roughly even chance at 47% while Brent fell 3%."


def test_hormuz_tile_reads_portwatch():
    desk = {"cols": {"snapshot": [["latest", {"kpis": [{"id": "hormuz", "value": "26+", "unit": "/day",
                                                        "source": "Vortexa via Bloomberg", "spark": [["2026-11", 26]]}]}]]}}
    pw = {"ok": True, "through": "2026-12-20", "rows": [{"name": "Strait of Hormuz", "prior": 24, "current": 26}]}
    assert B.kpi_mismatches(desk, pw, NOW)
    assert B.sync_kpis(desk, pw, NOW) and not B.sync_kpis(desk, pw, NOW)
    tile = desk["cols"]["snapshot"][0][1]["kpis"][0]
    assert tile["value"] == "26" and tile["unit"] == " vessels/week" and tile["source"] == "IMF PortWatch"
    assert tile["asOf"] == "2026-12-20" and "against 24" in tile["delta"]
    assert tile["spark"] == [["2026-12-13", 24], ["2026-12-20", 26]]
    assert B.kpi_mismatches(desk, pw, NOW) == []
    old = dict(pw, through="2026-11-20")
    assert B.hormuz_kpi(old, NOW) is None and B.kpi_mismatches(desk, old, NOW) == []


def test_main_keeps_the_ai_brief_panel_in_step(tmp_path, monkeypatch, capsys):
    import json
    desk = {"cols": {"scenarios": scenarios(), "briefs": [["2026-12-23", edition()]]}}
    (tmp_path / "desk.json").write_text(json.dumps(desk))
    (tmp_path / "ai-brief.json").write_text(json.dumps({"version": 2, "brief": edition()}, indent=1))
    monkeypatch.setattr(B, "DATA", tmp_path)
    assert B.main() == 0
    ai = json.loads((tmp_path / "ai-brief.json").read_text())
    assert ai["version"] == 2
    assert ai["brief"]["keyJudgments"][0]["t"] == "An armed stalemate is a roughly even chance at 51 per cent."
    out = capsys.readouterr().out
    assert "AI daily brief panel: Armed stalemate: brief says 46%, scenarios say 51%" in out
    assert "still disagree" not in out
    assert B.main() == 0 and "already match" in capsys.readouterr().out
