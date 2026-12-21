from datetime import datetime, timezone

import gulf_indices as df

NOW = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)   # 14:00 Gulf


def desk():
    return {"asOf": "2026-12-19T11:37:21Z", "cols": {
        "markets": [["gulf", {"asOf": "18 Dec 2026", "indices": [
            {"id": "dfm", "value": 6863.3, "date": "2026-12-18", "chg1d": -0.01, "chgSinceWar": 5.53, "ytd": 13.5,
             "spark": [["2026-02-27", 6503.5], ["2026-12-18", 6863.3]]},
            {"id": "tasi", "value": 9750.13, "date": "2026-12-16", "chg1d": -1.58, "chgSinceWar": -8.95},
        ]}]],
    }}


def chart(symbol, currency, points):
    return {"chart": {"result": [{"meta": {"symbol": symbol, "currency": currency},
                                  "timestamp": [int(datetime.fromisoformat(d + "T12:00:00+00:00").timestamp()) for d, _ in points],
                                  "indicators": {"quote": [{"close": [v for _, v in points]}]}}]}}


def test_index_close_applied_with_same_baselines():
    d = desk()
    payloads = {"DFMGI.AE": chart("DFMGI.AE", "AED", [("2026-12-18", 6863.3), ("2026-12-19", 6900.0)])}
    changed, skipped = df.update_indices(d, NOW, fetch=payloads.get)
    assert changed
    dfm, tasi = d["cols"]["markets"][0][1]["indices"]
    assert dfm["value"] == 6900.0 and dfm["date"] == "2026-12-19"
    assert dfm["chg1d"] == round((6900 / 6863.3 - 1) * 100, 2)
    assert abs(dfm["chgSinceWar"] - (6900 / 6503.5 - 1) * 100) < 0.05
    assert dfm["spark"][-1] == ["2026-12-19", 6900.0] and "Yahoo" in dfm["autoSource"]
    assert tasi["value"] == 9750.13 and any(s.startswith("tasi") for s in skipped)
    # Not checked again within the hour.
    assert df.update_indices(d, NOW, fetch=payloads.get) == (False, [])


def test_wrong_symbol_currency_or_jump_is_rejected():
    d = desk()
    payloads = {"DFMGI.AE": chart("DFMGI.AE", "USD", [("2026-12-19", 6900.0)]),
                "^TASI.SR": chart("^TASI.SR", "SAR", [("2026-12-17", 9700.0), ("2026-12-18", 14000.0)])}
    changed, skipped = df.update_indices(d, NOW, fetch=payloads.get)
    assert not changed
    dfm, tasi = d["cols"]["markets"][0][1]["indices"]
    assert dfm["value"] == 6863.3 and tasi["value"] == 9750.13
    assert any("too far" in s for s in skipped)


def test_older_session_is_not_applied():
    d = desk()
    payloads = {"DFMGI.AE": chart("DFMGI.AE", "AED", [("2026-12-17", 6864.24), ("2026-12-18", 6863.3)])}
    changed, _ = df.update_indices(d, NOW, fetch=payloads.get)
    assert not changed
