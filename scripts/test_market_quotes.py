from datetime import date

import pytest

import market_quotes
from market_quotes import candidates, merge_quotes, parse, splice


def test_retention_and_recovery():
    old = {"at": 100, "price": 74, "change": None}
    for update in (None, {"at": 99, "price": 72}):
        saved = merge_quotes({"BZ": old}, {"BZ": update, "CL": None})
        assert saved == {"BZ": {**old, "retained": True}}
        assert merge_quotes(saved, {"BZ": old}) == {"BZ": old}
        assert "retained" not in old


def test_missing_change_is_unknown():
    data = {"meta": {"symbol": "BZ=F", "currency": "USD", "regularMarketPrice": 74,
                     "regularMarketTime": 100}, "timestamp": [100],
            "indicators": {"quote": [{"close": [74]}]}}
    quote = parse({"chart": {"result": [data]}}, "BZ", 101)
    assert quote["change"] is None
    assert quote["at"] == 100
    assert quote["checkedAt"] == "1970-01-01T00:01:41+00:00"


def chart(symbol, **meta):
    return {"chart": {"result": [{"meta": {"symbol": symbol, "currency": "USD", "regularMarketPrice": 90,
                                           "regularMarketTime": 100, **meta}, "timestamp": [100],
                                  "indicators": {"quote": [{"close": [90]}]}}]}}


def test_named_contract_is_the_month_still_trading():
    assert candidates("BZ", date(2026, 12, 23)) == [("BZG27.NYM", "Feb 2027"), ("BZH27.NYM", "Mar 2027")]
    assert candidates("NG", date(2026, 12, 23))[0] == ("NGF27.NYM", "Jan 2027")
    assert candidates("BZ", date(2026, 11, 2))[0] == ("BZF27.NYM", "Jan 2027")
    assert candidates("GC", date(2026, 12, 23)) == []


def test_named_contract_wins_until_it_stops_printing(monkeypatch):
    now = 1_798_029_464   # 23 Dec 2026
    stamps = {"BZG27.NYM": now - 600, "BZH27.NYM": now - 60, "BZ=F": now - 60}
    monkeypatch.setattr(market_quotes.time, "time", lambda: now)
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda s, span: chart(s, regularMarketTime=stamps[s]))
    assert market_quotes.collect("BZ")["contract"] == "Feb 2027"
    stamps["BZG27.NYM"] = now - 86400
    assert market_quotes.collect("BZ")["contract"] == "Mar 2027"


def test_units_and_currency():
    row = parse(chart("KC=F", currency="USX", regularMarketPrice=284.9, shortName="Coffee May 27"), "KC", 101)
    assert (row["price"], row["contract"]) == (6.281, "May 2027")
    with pytest.raises(ValueError):
        parse(chart("TTF=F"), "TTF", 101)   # quoted in dollars, expected in euros


def test_expired_month_is_replaced_in_recent_history():
    old = [(f"2026-01-{d:02d}", 100.0) for d in range(1, 32)] * 7
    assert splice(old + [("2026-12-22", 2852.75)], [("2026-12-21", 2777.75), ("2026-12-22", 2737.75)])[-1][1] == 2737.75
    assert splice(old + [("2026-12-22", 93.9)], [("2026-12-22", 93.9)])[-1][1] == 93.9
    # Aluminium, 29 Dec 2026: the newest bar had moved to March while the one before it was still December's.
    mixed = old + [("2026-12-28", 2655.75), ("2026-12-29", 2578.75)]
    assert splice(mixed, [("2026-12-28", 2564.75), ("2026-12-29", 2578.75)])[-2:] == [("2026-12-28", 2564.75), ("2026-12-29", 2578.75)]


def test_the_month_is_the_contract_trading_at_the_quoted_price(monkeypatch):
    now = 1_798_029_464   # 23 Dec 2026
    prices = {"CC=F": 5743, "CCH27.NYB": 5743, "CCK27.NYB": 5812, "CCN27.NYB": 5850}

    def served(symbol, span):
        return chart(symbol, regularMarketPrice=prices[symbol], regularMarketTime=now - 60, shortName="Cocoa May 27") if symbol in prices else None
    monkeypatch.setattr(market_quotes.time, "time", lambda: now)
    monkeypatch.setattr(market_quotes, "fetch_chart", served)
    assert market_quotes.collect("CC")["contract"] == "Mar 2027"      # Yahoo's own label says May
    prices["CC=F"] = 5600
    assert "contract" not in market_quotes.collect("CC")              # no month is better than a wrong one


def test_currency_bars_keep_their_own_day_in_summer(monkeypatch):
    # Yahoo's bar for Wednesday 1 July 2026 starts at 23:00 UTC on 30 June.
    data = {"meta": {"symbol": "EGP=X", "currency": "EGP", "exchangeTimezoneName": "Europe/London"}, "timestamp": [1_782_860_400],
            "indicators": {"quote": [{"close": [50.1]}]}}
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: {"chart": {"result": [data]}})
    assert market_quotes.daily_history("EGP=X", "EGP", 1, date(2026, 7, 8)) == [("2026-07-01", 50.1)]


def test_invalid_quote_cannot_block_recovery_or_replace_a_good_price(monkeypatch):
    monkeypatch.setattr(market_quotes.time, "time", lambda: 100)
    valid = {"symbol": "BZG27.NYM", "contract": "Feb 2027", "at": 99, "price": 72}
    for bad in ({"at": 101}, {"at": True}, {"price": 0}, {"price": float("nan")},
                {"symbol": "CL=F"}, {"contract": "Mar 2027"}, {"contract": 123}):
        invalid = {"BZ": {**valid, **bad}}
        assert merge_quotes(invalid, {"BZ": valid}) == {"BZ": valid}
        assert merge_quotes({"BZ": valid}, invalid) == {"BZ": {**valid, "retained": True}}
        assert merge_quotes(invalid, {"BZ": None}) == {}


def test_malformed_bars_are_isolated_from_good_tick(monkeypatch):
    data = chart("CL=F")
    with pytest.raises(ValueError):
        parse(data, "CL", 99)
    data["chart"]["result"][0]["timestamp"] = [None]
    assert parse(data, "CL", 101)["trend"] == []
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: data)
    with pytest.raises(ValueError):
        market_quotes.daily_history("CL=F", "USD", 1, date(2026, 12, 23))


@pytest.mark.parametrize("currency", [None, "EUR"])
def test_history_requires_currency(monkeypatch, currency):
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: chart("CL=F", currency=currency))
    with pytest.raises(ValueError):
        market_quotes.daily_history("CL=F", "USD", 1, date(2026, 12, 23))


def test_inferred_delivery_month_must_be_unique(monkeypatch):
    now = 1_798_029_464
    prices = {"CC=F": 5743, "CCH27.NYB": 5743, "CCK27.NYB": 5744}
    monkeypatch.setattr(market_quotes.time, "time", lambda: now)
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda s, _: chart(s, regularMarketPrice=prices[s],
                        regularMarketTime=now, shortName="Cocoa May 27") if s in prices else None)
    row = market_quotes.collect("CC")
    assert "contract" not in row and "contractBasis" not in row
    prices["CCK27.NYB"] = 5800
    assert market_quotes.collect("CC")["contractBasis"] == "price-match"


def test_named_history_requires_recent_observation_and_retains_provenance(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import refresh_commodities as commodities

    now = datetime(2026, 12, 23, tzinfo=timezone.utc)
    quote = {"at": now.timestamp(), "price": 90, "symbol": "BZG27.NYM", "contract": "Feb 2027"}
    history = [((now.date() - timedelta(days=i)).isoformat(), 90) for i in range(240, 0, -1)]
    calls = []

    def fetch(symbol, *_):
        calls.append(symbol)
        return history if symbol == "BZ=F" else [(day, 91) for day, _ in history]

    monkeypatch.setattr(commodities, "daily_history", fetch)
    for bad in ({"retained": True}, {"at": now.timestamp() - 5 * 86400}, {"contract": "Bad"},
                {"at": now.timestamp() + 10}, {"symbol": "NG=F"}):
        result = commodities.collect_daily("brent", {}, now, {"BZ": {**quote, **bad}})
        assert calls == ["BZ=F"]
        assert "namedHistory" not in result and result["observations"] == history
        calls.clear()
    result = commodities.collect_daily("brent", {}, now, {"BZ": quote})
    assert result["observations"][-1][1] == 91
    assert result["namedHistory"] == {"symbol": "BZG27.NYM", "contract": "Feb 2027",
                                      "from": history[-10][0], "through": history[-1][0],
                                      "sourceUrl": "https://finance.yahoo.com/quote/BZG27.NYM/"}
    monkeypatch.setattr(commodities, "daily_history", lambda *_: history[:-1])
    kept = commodities.collect_daily("brent", result, now, {})
    assert kept["status"] == "retained" and kept["namedHistory"] == result["namedHistory"]
    assert kept["observations"] == result["observations"]


@pytest.mark.parametrize("key,symbol", [("dubai-crude", "DCB=F"), ("jkm", "JKM=F")])
def test_nymex_null_currency_requires_exact_listing_and_matching_usd_history(monkeypatch, key, symbol):
    from datetime import datetime, timedelta, timezone
    import refresh_commodities as commodities

    now = datetime(2026, 12, 27, tzinfo=timezone.utc)
    data = chart(symbol, currency=None, isCMEFuture=True, exchangeName="NYM", instrumentType="ALTSYMBOL")
    result = data["chart"]["result"][0]
    dates = [now - timedelta(days=i) for i in range(240, 0, -1)]
    closes = [80.0 + i/100 for i in range(len(dates))]
    result["timestamp"] = [day.timestamp() for day in dates]
    result["indicators"]["quote"][0]["close"] = closes
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: data)
    prior = [[day.date().isoformat(), close] for day, close in zip(dates[:-1], closes[:-1])]
    previous = {"id": key, "sourceUrl": f"https://finance.yahoo.com/quote/{symbol}/",
                "unit": commodities.DAILY[key][1], "frequency": "Daily", "observations": prior}
    assert commodities.collect_daily(key, {}, now, {})["status"] == "unavailable"
    assert commodities.collect_daily(key, dict(previous, unit="EUR"), now, {})["status"] == "unavailable"
    fresh = commodities.collect_daily(key, previous, now, {})
    assert fresh["status"] == "ok" and fresh["observations"][-1] == ("2026-12-26", closes[-1])
    assert fresh["currencyAnchor"] == prior[-5:] and fresh["currencyBasis"] == "inferred"
    assert "USD inferred" in fresh["source"] and "USD inferred" in fresh["sourceLabel"]
    for bad in ({"frequency": "Weekly"}, {"id": "wti"}, {"sourceUrl": "https://finance.yahoo.com/quote/CL=F/"}):
        assert commodities.collect_daily(key, {**previous, **bad}, now, {})["status"] == "unavailable"
    for bad in ({"observations": [prior[-1]] * 5}, {"observations": [*prior[:-1], [prior[-1][0], 55]]},
                {"observations": prior[:2]}):
        assert commodities.collect_daily(key, {**previous, **bad}, now, {})["status"] == "retained"
    saved = result["meta"].copy()
    for bad in ({"currency": "EUR"}, {"currency": ""}, {"symbol": "CL=F"}, {"isCMEFuture": 1},
                {"exchangeName": "CMX"}, {"instrumentType": "FUTURE"}):
        result["meta"] = {**saved, **bad}
        row = commodities.collect_daily(key, previous, now, {})
        assert row["status"] == "retained" and row["observations"] == prior
    retained = commodities.collect_daily(key, fresh, now, {})
    assert retained["status"] == "retained" and retained["currencyAnchor"] == prior[-5:]
    assert retained["sourceLabel"] == fresh["sourceLabel"] and retained["currencyBasis"] == "inferred"
    result["meta"] = saved
    assert commodities.collect_daily(key, fresh, now, {})["currencyAnchor"] == prior[-5:]
    for index in (-1, -2):
        original = closes[index]
        closes[index] *= 100
        assert commodities.collect_daily(key, previous, now, {})["status"] == "retained"
        assert commodities.collect_daily(key, fresh, now, {})["status"] == "retained"
        closes[index] = original
    original = closes[-4:-1]
    closes[-4:-1] = [30, 31, 32]
    assert commodities.collect_daily(key, previous, now, {})["status"] == "retained"
    closes[-4:-1] = original
    del saved["currency"]
    assert commodities.collect_daily(key, previous, now, {})["status"] == "retained"
    saved["currency"] = "USD"
    explicit = commodities.collect_daily(key, fresh, now, {})
    assert explicit["status"] == "ok" and "currencyBasis" not in explicit and "currencyAnchor" not in explicit
    assert explicit["sourceLabel"] == "Yahoo Finance"


def test_fred_limits_download_to_today_and_rejects_future_rates(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from urllib.parse import parse_qs, urlsplit
    import refresh_commodities as commodities

    now = datetime(2026, 12, 27, tzinfo=timezone.utc)
    rows = ["observation_date,IORB"] + [f"{now.date() - timedelta(days=i)},4.15" for i in range(239, -1, -1)]

    def serve(url, timeout):
        query = parse_qs(urlsplit(url).query)
        assert query == {"id": ["IORB"], "cosd": ["2023-12-25"], "coed": ["2026-12-27"]}
        return "\n".join(rows).encode()

    monkeypatch.setattr(commodities, "fetch", serve)
    current = commodities.collect("iorb", {}, now)
    assert current["status"] == "ok" and current["observations"][-1] == ("2026-12-27", 4.15)
    rows.append("2026-12-28,4.15")
    retained = commodities.collect("iorb", current, now)
    assert retained["status"] == "retained" and retained["observations"] == current["observations"]

    rows[-1] = "2026-12-27,9.99"
    assert commodities.collect("iorb", current, now)["status"] == "retained"


@pytest.mark.parametrize("currency", ["EGP", "TRY", "ILS"])
def test_usd_fx_aliases_preserve_orientation_and_canonical_symbol(monkeypatch, currency):
    canonical = f"{currency}=X"
    alias = f"USD{currency}=X"
    payload = chart(alias, currency=currency, shortName=f"USD/{currency}", exchangeName="CCY",
                    instrumentType="CURRENCY", exchangeTimezoneName="Europe/London")
    row = payload["chart"]["result"][0]
    row["timestamp"] = [1_782_860_400]  # midnight in London, still 30 June UTC
    meta = row["meta"]
    meta["regularMarketTime"] = row["timestamp"][0]
    now = meta["regularMarketTime"] + 60
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: payload)

    def history():
        return market_quotes.daily_history(canonical, currency, 1, date(2026, 7, 8))

    for symbol in (canonical, alias):
        meta["symbol"] = symbol
        assert parse(payload, currency, now)["symbol"] == canonical
        assert history() == [("2026-07-01", 90)]
        for field, wrong in (("symbol", f"{currency}USD=X"), ("symbol", "USDEUR=X"),
                             ("shortName", f"{currency}/USD"), ("shortName", "USD/EUR"),
                             ("exchangeName", "NYM"), ("instrumentType", "FUTURE"),
                             ("currency", "USD"), ("currency", None)):
            value = meta[field]
            meta[field] = wrong
            with pytest.raises(ValueError):
                parse(payload, currency, now)
            with pytest.raises(ValueError):
                history()
            meta[field] = value

    for key in ("shortName", "exchangeName", "instrumentType", "currency", "symbol"):
        value = meta.pop(key)
        with pytest.raises(ValueError):
            parse(payload, currency, now)
        with pytest.raises(ValueError):
            history()
        meta[key] = value
    with pytest.raises(ValueError):
        parse(payload, currency, now, alias)
    with pytest.raises(ValueError):
        market_quotes.daily_history(alias, currency, 1, date(2026, 7, 8))
    with pytest.raises(ValueError):
        parse(chart("USDBZ=F"), "BZ", 101)


def test_the_close_behind_a_price_survives_the_end_of_its_session(monkeypatch):
    """Yahoo measures a last trade from that day's own settlement once New York has passed 18:00."""
    from datetime import datetime

    at = lambda text: datetime.fromisoformat(text).timestamp()
    clock = lambda text: monkeypatch.setattr(market_quotes.time, "time", lambda: at(text))
    trade = {"price": 63.99, "at": at("2026-12-29T14:54:00+00:00"), "change": -4.135, "symbol": "TTF=F", "contract": "Jan 2027"}
    clock("2026-12-29T16:00:00+00:00")
    saved = merge_quotes({}, {"TTF": trade})
    assert saved["TTF"]["previousClose"] == pytest.approx(66.75, abs=0.01)
    clock("2026-12-29T23:16:00+00:00")
    rolled = {**trade, "change": -0.103}
    assert merge_quotes(saved, {"TTF": rolled})["TTF"]["previousClose"] == saved["TTF"]["previousClose"]
    assert merge_quotes(saved, {"TTF": {**rolled, "at": trade["at"] + 600, "price": 64}})["TTF"]["previousClose"] == saved["TTF"]["previousClose"]
    # A trade nobody saw in its session, or another contract, has no close to keep.
    assert "previousClose" not in merge_quotes({}, {"TTF": rolled})["TTF"]
    assert "previousClose" not in merge_quotes(saved, {"TTF": {**rolled, "contract": "Feb 2027"}})["TTF"]
    clock("2026-12-30T12:00:00+00:00")
    assert "previousClose" not in merge_quotes(saved, {"TTF": {**trade, "at": at("2026-12-30T10:00:00+00:00"), "change": None}})["TTF"]
    assert merge_quotes(saved, {"TTF": None})["TTF"]["previousClose"] == saved["TTF"]["previousClose"]
