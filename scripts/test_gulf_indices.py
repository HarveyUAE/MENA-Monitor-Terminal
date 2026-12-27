from datetime import date, datetime, timedelta, timezone
import json

import pytest

import gulf_indices as df

NOW = datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)   # 17:00 Gulf


def desk():
    return {"asOf": "2026-12-21T11:37:21Z", "cols": {
        "markets": [["gulf", {"asOf": "18 Dec 2026", "indices": [
            {"id": "dfm", "value": 6863.3, "date": "2026-12-18", "chg1d": -0.01, "chgSinceWar": 5.53, "ytd": 13.5,
             "spark": [["2026-02-27", 6503.5], ["2026-12-18", 6863.3]]},
            {"id": "tasi", "value": 9750.13, "date": "2026-12-16", "chg1d": -1.58, "chgSinceWar": -8.95},
        ]}]],
    }}


def chart(symbol, currency, points, end=None):
    meta = {"symbol": symbol, "currency": currency}
    if end:
        meta["currentTradingPeriod"] = {"regular": {"start": end - 5 * 3600, "end": end}}
    return {"chart": {"result": [{"meta": meta,
                                  "timestamp": [int(datetime.fromisoformat(d + "T06:00:00+00:00").timestamp()) for d, _ in points],
                                  "indicators": {"quote": [{"close": [v for _, v in points]}]}}]}}


def test_index_close_applied_with_same_baselines():
    d = desk()
    payloads = {"DFMGI.AE": chart("DFMGI.AE", "AED", [("2026-12-18", 6863.3), ("2026-12-21", 6900.0)])}
    changed, skipped = df.update_indices(d, NOW, fetch=payloads.get)
    assert changed
    dfm, tasi = d["cols"]["markets"][0][1]["indices"]
    assert dfm["value"] == 6900.0 and dfm["date"] == "2026-12-21"
    assert dfm["chg1d"] == round((6900 / 6863.3 - 1) * 100, 2)
    assert abs(dfm["chgSinceWar"] - (6900 / 6503.5 - 1) * 100) < 0.05
    assert dfm["spark"][-1] == ["2026-12-21", 6900.0] and "Yahoo" in dfm["autoSource"]
    assert tasi["value"] == 9750.13 and any(s.startswith("tasi") for s in skipped)
    # Not checked again within the hour.
    assert df.update_indices(d, NOW, fetch=payloads.get) == (False, [])


def test_wrong_symbol_currency_or_jump_is_rejected():
    d = desk()
    payloads = {"DFMGI.AE": chart("DFMGI.AE", "USD", [("2026-12-21", 6900.0)]),
                "^TASI.SR": chart("^TASI.SR", "SAR", [("2026-12-17", 9700.0), ("2026-12-20", 14000.0)])}
    changed, skipped = df.update_indices(d, NOW, fetch=payloads.get)
    assert changed  # cleared unsupported daily moves, without accepting invalid closes
    dfm, tasi = d["cols"]["markets"][0][1]["indices"]
    assert dfm["value"] == 6863.3 and tasi["value"] == 9750.13
    assert any("too far" in s for s in skipped)


def test_older_session_is_not_applied():
    d = desk()
    payloads = {"DFMGI.AE": chart("DFMGI.AE", "AED", [("2026-12-17", 6864.24)])}
    changed, _ = df.update_indices(d, NOW, fetch=payloads.get)
    assert d["cols"]["markets"][0][1]["indices"][0]["date"] == "2026-12-18"


def test_session_still_trading_is_left_out_then_corrected_after_the_close():
    d = desk()
    morning = datetime(2026, 12, 21, 6, 30, tzinfo=timezone.utc)          # 10:30 Dubai, DFM open
    close_at = int(datetime(2026, 12, 21, 11, 0, tzinfo=timezone.utc).timestamp())
    payload = chart("DFMGI.AE", "AED", [("2026-12-18", 6880.0), ("2026-12-21", 6950.0)], end=close_at)
    changed, _ = df.update_indices(d, morning, fetch={"DFMGI.AE": payload}.get)
    dfm = d["cols"]["markets"][0][1]["indices"][0]
    assert changed and dfm["date"] == "2026-12-18" and dfm["value"] == 6880.0     # today's intraday bar skipped
    evening = datetime(2026, 12, 21, 12, 30, tzinfo=timezone.utc)
    changed, _ = df.update_indices(d, evening, fetch={"DFMGI.AE": payload}.get)
    assert changed and dfm["date"] == "2026-12-21" and dfm["value"] == 6950.0
    assert dfm["chg1d"] == round((6950 / 6880 - 1) * 100, 2)


def test_same_session_published_intraday_is_corrected_to_the_close():
    d = desk()
    dfm = d["cols"]["markets"][0][1]["indices"][0]
    dfm.update(value=6863.79, date="2026-12-21")
    later = datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)
    payload = chart("DFMGI.AE", "AED", [("2026-12-18", 6863.3), ("2026-12-21", 6900.0)])
    changed, _ = df.update_indices(d, later, fetch={"DFMGI.AE": payload}.get)
    assert changed and dfm["value"] == 6900.0 and dfm["date"] == "2026-12-21"


@pytest.mark.parametrize("key,level,prior,change", [
    ("tasi", 9957.83, 9831.03, 1.29), ("egx30", 50302.90, 50029.36, 0.55),
])
def test_repair_missing_17_dec_even_if_latest_price_unchanged(key, level, prior, change):
    symbols, currency, _ = df.INDEXES[key]
    row = {"id": key, "value": level, "date": "2026-12-20", "chg1d": -1.58,
           "spark": [["2026-12-16", level-50], ["2026-12-20", level]]}
    data = {"cols": {"markets": [["gulf", {"indices": [row], "autoCheckedAt": df.iso(NOW)}]]}}
    payload = chart(symbols[0], currency, [(row["date"], level)])
    changed, _ = df.update_indices(data, NOW, fetch={symbols[0]: payload}.get)
    assert changed and row["closeStatus"] == "closed"
    assert row["chg1d"] == change and row["previousDate"] == "2026-12-17"
    assert row["previousClose"] == prior and ["2026-12-17", prior] in row["spark"]
    assert row["previousSource"] == "Mubasher" and row["previousUrl"] == df.vendor_url(key)
    assert row["closeSource"] == "Yahoo Finance" and row["closeCheckedAt"] == df.iso(NOW)


def test_single_bar_missing_previous_session_clears_return_and_stale_provenance():
    row = {"id": "dfm", "value": 6800, "date": "2026-12-14", "chg1d": 1.2,
           "previousDate": "2026-12-11", "previousClose": 6740,
           "spark": [["2026-12-14", 6800], ["2026-12-16", 6808]]}
    df.reconcile(row, NOW, [("2026-12-17", 6850)], [], "DFMGI.AE")
    assert row["chg1d"] is row["previousDate"] is row["previousClose"] is None
    assert row["previousSource"] is row["previousUrl"] is None
    assert row["date"] == "2026-12-17" and row["value"] == 6850


def test_wrong_period_weekends_future_dates_and_cached_intraday():
    symbol = "FADGI.FGI"
    payload = chart(symbol, "AED", [("2026-12-19", 10110), ("2026-12-21", 10169.09), ("2026-12-22", 10100)],
                    end=int(datetime(2026, 12, 18, 11, tzinfo=timezone.utc).timestamp()))
    morning = NOW.replace(hour=6, minute=34)
    assert df.daily_closes(payload, symbol, "AED", 4, morning) == []
    payload["chart"]["result"][0]["meta"]["regularMarketTime"] = int(morning.timestamp())
    assert df.daily_closes(payload, symbol, "AED", 4, NOW) == []
    payload["chart"]["result"][0]["meta"]["symbol"] = "OTHER"
    assert df.daily_closes(payload, symbol, "AED", 4, NOW) == []


def test_legacy_premature_close_never_becomes_history():
    row = {"id": "fadgi", "date": "2026-12-21", "value": 10169.09,
           "autoSource": "Yahoo Finance daily close (FADGI.FGI), delayed; checked 2026-12-21T06:34:15Z",
           "spark": [["2026-12-21", 10169.09]]}
    df.reconcile(row, NOW.replace(hour=7), [], [], "FADGI.FGI")
    assert row["closeStatus"] == "unverified" and row["chg1d"] is None
    df.reconcile(row, NOW, [("2026-12-21", 10164.67)], [], "FADGI.FGI")
    assert row["closeStatus"] == "closed" and row["chg1d"] == .05
    assert ["2026-12-21", 10169.09] not in row["spark"]


def test_vendor_chart_requires_exact_market_code_and_completed_daily_bar():
    data = {"code": "TASI", "interval": "1d", "period": "3m", "candles": [
        {"time": 1797465600000, "close": 9831.03}, {"time": 1797724800000, "close": 9957.83},
        {"time": 1797811200000, "close": 9900}]}
    page = "<html>" + json.dumps(data) + "</html>"
    assert df.vendor_closes("egx30", page, NOW) == []
    assert df.vendor_closes("tasi", page, NOW.replace(hour=8)) == [
        ("2026-12-17", 9831.03), ("2026-12-20", 9957.83)]
    assert df.vendor_closes("tasi", page.replace("1d", "1m"), NOW) == []


def test_calendar_holidays_and_egypt_daylight_saving():
    assert df.prior_session("bhb", "2026-12-20") == "2026-12-15"
    assert df.prior_session("kw_all", "2026-03-02") == "2026-02-24"
    assert df.prior_session("tasi", "2026-12-20") == "2026-12-17"
    assert df.prior_session("dfm", "2026-12-21") == "2026-12-18"
    assert datetime(2026, 7, 2, tzinfo=df.exchange_zone("egx30")).utcoffset() == timedelta(hours=3)


@pytest.mark.parametrize("key,code,base,price,prior", [
    ("kw_all", "BKA", 8572.31, 8615.25, 8602.221), ("kw_premier", "BKP", 9155.77, 9065.04, 9052.01),
])
def test_kuwait_exchange_bulletin_uses_exact_ticker_and_dates(key, code, base, price, prior):
    data = json.dumps([{"DisplayTicker": code, "Last": price, "TransactionDate": 20261221,
                        "PrevTradedDate": 20261220, "PreviousClosed": prior}])
    assert df.kuwait_closes(key, data, "2026-12-20", NOW) == []
    assert df.kuwait_closes(key, data, "2026-12-21", NOW.replace(hour=8)) == []
    assert df.kuwait_closes(key, data.replace(code, "OTHER"), "2026-12-21", NOW) == []
    closes = df.kuwait_closes(key, data, "2026-12-21", NOW)
    row = {"id": key, "date": "2026-12-16", "value": price, "spark": [["2026-02-26", base]]}
    df.reconcile(row, NOW, [], [], df.INDEXES[key][0][0], closes)
    assert row["preWarAnchor"] == ["2026-02-24", base] and row["preWarUrl"].endswith("TD=20260224")
    assert "2026-02-26" not in dict(row["spark"])
    assert row["closeSource"] == row["previousSource"] == "Boursa Kuwait"
    assert row["previousClose"] == round(prior, 2) and row["previousDate"] == "2026-12-20"


@pytest.mark.parametrize("key", df.INDEXES)
def test_prewar_anchor_survives_more_than_sixty_new_observations(key):
    base_day = df.prior_session(key, "2026-02-28")
    base = df.KUWAIT[key][1] if key in df.KUWAIT else 10000.0
    row = {"id": key, "value": base, "date": base_day, "spark": [[base_day, base]]}
    day = date(2026, 4, 1)
    for i in range(1, 64):
        day += timedelta(days=1)
        while not df.session(key, day):
            day += timedelta(days=1)
        df.reconcile(row, NOW, [(day.isoformat(), base + i)], [], df.INDEXES[key][0][0])
    assert len(row["spark"]) == 60 and base_day not in dict(row["spark"])
    assert len(row["verifiedCloses"]) >= 63
    assert row["verifiedCloses"][-1] == [day.isoformat(), base + 63, "Yahoo Finance",
                                          df.yahoo_url(df.INDEXES[key][0][0])]
    assert row["preWarAnchor"] == [base_day, base]
    assert row["chgSinceWar"] == round(63/base*100, 2)


def test_adx_published_close_corrects_intraday_snapshot_without_vendor():
    row = {"id": "fadgi", "date": "2026-12-21", "value": 10169.09,
           "autoSource": "Yahoo Finance daily close (FADGI.FGI), delayed; checked 2026-12-21T06:34:15Z"}
    df.reconcile(row, NOW, [], [], "FADGI.FGI")
    assert row["closeSource"] == "Abu Dhabi Securities Exchange"
    assert row["closeCheckedAt"] == "2026-12-21T11:41:55Z"
    assert row["value"] == 10164.67 and row["previousClose"] == 10160.01
    assert row["previousDate"] == "2026-12-18" and row["chg1d"] == .05


def test_roll_one_bar_forward_with_verified_previous_close_preserves_retrieval_date():
    row = {"id": "tasi", "value": 9957.83, "date": "2026-12-20",
           "autoSource": "Yahoo Finance daily close (^TASI.SR), delayed; checked 2026-12-21T06:34:15Z"}
    df.reconcile(row, NOW, [("2026-12-21", 9910)], [], "^TASI.SR")
    assert row["previousClose"] == 9957.83 and row["previousDate"] == "2026-12-20"
    assert row["previousCheckedAt"] == "2026-12-21T06:34:15Z" and row["closeCheckedAt"] == df.iso(NOW)
    assert row["previousSource"] == "Yahoo Finance" and row["chg1d"] == -.48
    assert ["2026-12-17", 9831.03] in row["spark"]
    assert ["2026-12-17", 9831.03, "Mubasher", df.vendor_url("tasi")] in row["verifiedCloses"]
    row["spark"].insert(0, ["2026-12-01", 9000])
    df.reconcile(row, NOW, [], [], "^TASI.SR")
    assert all(point[0] != "2026-12-01" for point in row["verifiedCloses"])
    assert any(point[0] == "2026-12-17" for point in row["verifiedCloses"])


def test_isolated_vendor_outage_still_repairs_legacy_one_bar_release():
    row = {"id": "egx30", "value": 50302.9, "date": "2026-12-20", "chg1d": -1.3,
           "autoSource": "Yahoo Finance daily close (^CASE30), delayed; checked 2026-12-21T06:34:15Z"}
    df.reconcile(row, NOW, [], [], "^CASE30")
    assert row["previousClose"] == 50029.36 and row["chg1d"] == .55
    assert row["previousSource"] == "Mubasher" and row["previousCheckedAt"] == "2026-12-21"


def test_duplicate_session_and_future_market_time_do_not_overwrite_closes():
    data = chart("DFMGI.AE", "AED", [("2026-12-21", 6863.3), ("2026-12-21", 6900.0)])
    assert df.daily_closes(data, "DFMGI.AE", "AED", 4, NOW) == []
    data = chart("DFMGI.AE", "AED", [("2026-12-21", 6900.0)])
    data["chart"]["result"][0]["meta"]["regularMarketTime"] = NOW.timestamp() + 1
    assert df.daily_closes(data, "DFMGI.AE", "AED", 4, NOW) == []
    candle = {"time": 1797811200000, "close": 6900}
    body = json.dumps({"code": "DFMGI", "interval": "1d", "period": "3m", "candles": [candle]})
    assert df.vendor_closes("dfm", body, NOW)
    assert df.vendor_closes("dfm", body.replace("6900}", '6900}, {"time": 1797811200000, "close": 6810}'), NOW) == []


def test_damaged_cached_rows_and_future_refresh_clock_do_not_block_peers():
    d = desk()
    gulf = d["cols"]["markets"][0][1]
    gulf["autoCheckedAt"] = df.iso(NOW + timedelta(days=1))
    for row in gulf["indices"]:
        row.update(closeStatus="closed", verifiedCloses=[None, [], ["invalid"]])
    gulf["indices"].extend([None, {"id": "qe", "date": "bad", "value": 42}])
    data = chart("DFMGI.AE", "AED", [("2026-12-18", 6863.3), ("2026-12-21", 6900.0)])
    df.update_indices(d, NOW, fetch={"DFMGI.AE": data}.get)
    assert gulf["indices"][0]["value"] == 6900
