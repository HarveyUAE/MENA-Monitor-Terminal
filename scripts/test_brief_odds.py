import copy
import re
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
    assert brief["keyJudgments"][1]["t"] == "Renewed full-scale war has a roughly even chance at 47% while Brent fell 3%."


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
    assert tile["share"] == ""
    pw["rows"][0].update(usual=599, usualYear=2025)
    assert B.sync_kpis(desk, pw, NOW) and tile["share"] == "4% of 2025 average, AIS signals only"
    assert "an average of 599 a week in 2025" in tile["delta"]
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


def test_word_follows_the_band_even_when_the_figure_did_not_move():
    # 51 per cent sits in the same band as 46, so no figure moved, but the brief had called it "likely".
    brief = {"keyJudgments": [
        {"t": "An armed stalemate between the US and Iran is likely to persist at a 51 per cent probability."},
        {"t": "Under the contained attrition scenario at a 41 per cent probability, Houthi forces will very likely "
              "continue targeting Saudi energy infrastructure."}]}
    rows = [["iran", {"cases": [{"id": "base", "name": "Armed stalemate", "prob": 51}]}],
            ["redsea", {"cases": [{"id": "att", "name": "Contained attrition", "prob": 41}]}]]
    assert B.mismatches(brief, rows) == ['Armed stalemate: brief says "likely", scenarios say "roughly even chance"']
    assert B.sync_odds(brief, rows) == 1
    texts = [k["t"] for k in brief["keyJudgments"]]
    assert texts[0] == ("An armed stalemate between the US and Iran has a roughly even chance to persist "
                        "at a 51 per cent probability.")
    # "very likely" after the figure is about the Houthis' targeting, not the scenario, so it stays.
    assert "Houthi forces will very likely continue" in texts[1]
    assert B.mismatches(brief, rows) == [] and B.sync_odds(brief, rows) == 0


def test_reword_keeps_the_grammar():
    rows = lambda p: [["iran", {"cases": [{"id": "base", "name": "Armed stalemate", "prob": p}]}]]
    cases = [("Armed stalemate remains at a roughly even chance (46%).", 60, "Armed stalemate remains likely (60%)."),
             ("Armed stalemate is very likely at 85%.", 85, "Armed stalemate is very likely at 85%."),
             ("Armed stalemate is unlikely at 30%.", 60, "Armed stalemate is likely at 60%."),
             ("Armed stalemate is a roughly even odds bet at 48%.", 48, "Armed stalemate is a roughly even odds bet at 48%.")]
    for text, prob, want in cases:
        brief = {"t": text}
        hist = rows(prob)
        hist[0][1]["history"] = [{"p": {"base": float(re.search(r"(\d+)%", text).group(1))}}]
        B.sync_odds(brief, hist)
        assert brief["t"] == want


def test_a_word_that_cannot_be_reworded_is_reported():
    # "makes X likely" has no plain noun form, so the word stays and the hourly check reports it.
    brief = {"t": "Strikes make an armed stalemate likely at 51 per cent."}
    rows = [["iran", {"cases": [{"id": "base", "name": "Armed stalemate", "prob": 51}]}]]
    B.sync_odds(brief, rows)
    assert brief["t"] == "Strikes make an armed stalemate likely at 51 per cent."
    assert B.mismatches(brief, rows) == ['Armed stalemate: brief says "likely", scenarios say "roughly even chance"']


def test_one_band_table_for_brief_and_site():
    # The brief's words and Scenario outlook's labels must come from the same scale.
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for name in ("index.html", "changes.js"):
        table = re.search(r"const WEP\s*=\s*(\[\[.*?\]\]);", (root / name).read_text()).group(1)
        site = [(int(lo), word.lower()) for lo, word in re.findall(r"\[(\d+),\s*\"([^\"]+)\"\]", table)]
        assert site == B.BANDS, name


def test_an_unchanged_scenario_line_goes_when_the_odds_move():
    line = "Attacks widened. The baseline scenario of an armed stalemate remains unchanged."
    brief = {**edition(), "change": line}
    B.sync_odds(brief, scenarios())
    assert brief["change"] == "Attacks widened."
    small = {**edition(), "change": line}
    B.sync_odds(small, scenarios(base=47, esc=37))
    assert small["change"] == line


def test_conditional_odds_keep_identity_across_sync_and_ignore_operational_numbers():
    rows = [["redsea", {"assessedAt": "2026-12-26T09:46Z", "history": [{"p": {"esc": 52}}],
                        "cases": [{"id": "esc", "name": "Red Sea export crisis", "prob": 55}]}]]
    impact = "A Red Sea export crisis could cut traffic by 52%."
    brief = {"keyJudgments": [{"t": "There is a Red Sea export crisis chance at 52 per cent."}, {"t": impact}]}
    B.sync_odds(brief, rows)
    forecast, other = brief["keyJudgments"]
    assert forecast["scenario"] == {"set": "redsea", "case": "esc", "assessedAt": rows[0][1]["assessedAt"]}
    assert "Iran base case" in forecast["t"] and "55 per cent" in forecast["t"]
    assert other == {"t": impact}
    assert B.sync_odds(brief, rows) == 0


def test_only_explicit_forecast_clauses_can_change_or_gain_provenance():
    rows = [["redsea", {"assessedAt": "2026-12-26T09:46Z", "history": [{"p": {"esc": 47}}],
                        "cases": [{"id": "esc", "name": "Red Sea export crisis", "prob": 52}]}]]
    for text in ("A Red Sea export crisis remains possible; transits were at 47%.",
                 "During a Red Sea export crisis, transit volumes would fall 47%.",
                 "Red Sea export crisis fears pushed fuel prices 47% higher.",
                 "Freight rose 47% amid fears of a Red Sea export crisis.",
                 "A Red Sea export crisis could cut traffic by 47%."):
        brief = {"keyJudgments": [{"t": text}]}
        assert B.mismatches(brief, rows) == []
        assert B.sync_odds(brief, rows) == 0
        assert brief["keyJudgments"] == [{"t": text}]
    for text in ("The probability of a Red Sea export crisis rose to 47%.",
                 "There is a 47% chance of a Red Sea export crisis.",
                 "There is a roughly even chance of a Red Sea export crisis, at 47 per cent.",
                 "A Red Sea export crisis has a roughly even chance of emerging at 47 per cent."):
        brief = {"keyJudgments": [{"t": text + " Transits fell 47%."}]}
        assert len(B.mismatches(brief, rows)) == 1
        B.sync_odds(brief, rows)
        item = brief["keyJudgments"][0]
        assert item["scenario"]["case"] == "esc"
        assert "52" in item["t"] and item["t"].endswith("Transits fell 47%.")
        assert B.sync_odds(brief, rows) == 0
