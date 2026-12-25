#!/usr/bin/env python3
"""Refresh data/tv.json: live YouTube video IDs, embeddability and ownership labels.

Conservative by design:
- The default playback path is the official YouTube embed. A channel is only
  marked `embeddable` when YouTube's public oEmbed endpoint answers 200 for the
  live video ID we found. 401/403 means embedding is disabled by the owner.
- Direct HLS URLs are kept only for an explicit allowlist (DW and
  Al Jazeera English/Arabic) and are an opt-in mode in the UI.
- No request here bypasses a restriction: plain GETs with an honest User-Agent
  string, no cookies, no consent-cookie tricks, no proxies.
- Nothing is invented: a channel with no live ID found has no `video` field.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atomic_io import write_json  # noqa: E402
from safe_http import open_url, read_capped  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TV_OUT = os.path.join(ROOT, "data", "tv.json")
UA = "Mozilla/5.0 (compatible; MENAMonitorTV/1.0; +https://github.com)"
KEEP_PREVIOUS = timedelta(hours=48)  # reuse a prior verified ID when a fetch fails
REWRITE_EVERY = timedelta(hours=6)  # avoid a commit on every run when nothing changed

# Direct HLS is opt-in and limited to broadcasters that distribute these live
# streams to third parties. Everything else is YouTube embed or link-out.
HLS_ALLOWLIST = {
    "Al Jazeera English": "https://live-hls-apps-aje-fa.getaj.net/AJE/index.m3u8",
    "Al Jazeera Arabic": "https://live-hls-web-aja.getaj.net/AJA/index.m3u8",
    "DW News": "https://dwamdstream102.akamaized.net/hls/live/2015525/dwstream102/index.m3u8",
}

# slot: regional-en | gulf-ar | markets | intl   (see tv.js SLOTS)
# funding: shown on every channel. perspective: one line on editorial stance.
CHANNELS = {
    "Al Jazeera English": dict(channel="UCNye-wNBqNL5ZzHSJj3l8Bg", handle="aljazeeraenglish", slot="regional-en",
                               lang="English", funding="Qatar-funded",
                               perspective="Qatar-based network; Qatar is a mediator in the Iran war",
                               site="https://www.aljazeera.com/live"),
    "Al Jazeera Arabic": dict(channel="UCfiwzLy-8yKzIbsmZTzxDgw", handle="aljazeera", slot="regional-en",
                              lang="Arabic", funding="Qatar-funded",
                              perspective="Qatar-based network; Arabic service",
                              site="https://www.aljazeera.net/live"),
    "TRT World": dict(channel="UC7fWeaHhqgM4Ry-RMpM2YYw", handle="trtworld", slot="regional-en",
                      lang="English", funding="Turkish state broadcaster",
                      perspective="State-funded; Turkish government perspective",
                      site="https://www.trtworld.com/live"),
    "i24NEWS English": dict(channel="UCvHDpsWKADrDia0c99X37vg", handle="i24NEWS_EN", slot="regional-en",
                            lang="English", funding="Israel-based, privately owned",
                            perspective="Israeli perspective; use as a counter-view to Qatar and Turkey",
                            site="https://www.i24news.tv/en/live"),
    "Al Hadath": dict(channel=None, handle="alhadath", slot="gulf-ar",
                      lang="Arabic", funding="Saudi-owned (MBC Group)",
                      perspective="Saudi-aligned; rolling conflict coverage",
                      site="https://www.alhadath.net/"),
    "Sky News Arabia": dict(channel="UCIJXOvggjKtCagMfxvcCzAA", handle="skynewsarabia", slot="gulf-ar",
                            lang="Arabic", funding="Abu Dhabi-based commercial",
                            perspective="UAE-based; Gulf-aligned editorial line",
                            site="https://www.skynewsarabia.com/live"),
    "Bloomberg TV": dict(channel="UCIALMKvObZNtJ6AmdCLP7Lg", handle="markets", slot="markets",
                         lang="English", funding="Commercial (Bloomberg LP)",
                         perspective="Markets and business focus",
                         site="https://www.bloomberg.com/live"),
    # Renamed from "Asharq News" (Asharq Business with Bloomberg rebranded, June 2026). Same 24/7 stream, same
    # channel. Do not point this at @AsharqBusiness: its /live page serves Radio Asharq.
    "Asharq Bloomberg": dict(channel="UCRJUVYt9gjg8MnlGacySUdg", handle="AsharqNews", slot="markets",
                             lang="Arabic", funding="Saudi-owned (SRMG), Bloomberg content partner",
                             perspective="Saudi-owned; Arabic business and markets, Bloomberg content (formerly Asharq News)",
                             site="https://asharq.com/videos/live/"),
    # Confirmed by the owner on 2026-12-06: https://www.youtube.com/live/OLbqCS3OrPM is the CNBC Arabia live
    # stream and belongs to @cnbcarabiaTV. The old handle CNBCArabia is a different, empty channel.
    # No video ID is hard-coded: the refresher finds the live one.
    "CNBC Arabia": dict(channel="UCsHdPPJXT-yKVTLGkn3DSvQ", handle="cnbcarabiaTV", slot="markets",
                        lang="Arabic", funding="Commercial; CNBC franchise (Middle East Business News, Dubai)",
                        perspective="Dubai-based Arabic business channel; Gulf markets focus",
                        site="https://www.cnbcarabia.com/"),
    "DW News": dict(channel="UCknLrEdhRCp1aegoMqRaCZg", handle="dwnews", slot="intl",
                    lang="English", funding="German state-funded",
                    perspective="German public international broadcaster",
                    site="https://www.dw.com/en/live-tv/channel-english"),
    "BBC News Arabic": dict(channel="UCelk6aHijZq-GJBBB9YpReA", handle="BBCNewsArabic", slot="intl",
                            lang="Arabic", funding="UK public broadcaster",
                            perspective="UK public broadcaster; Arabic service",
                            site="https://www.bbc.com/arabic/live"),
    "Sky News": dict(channel="UCoMdktPbSTixAyNGwb-UYkQ", handle="SkyNews", slot="intl",
                     lang="English", funding="Commercial (Comcast)",
                     perspective="UK commercial broadcaster",
                     site="https://news.sky.com/watch-live"),
}

# Link-out only: never embedded, never given an HLS URL.
LINK_OUT = {
    "CNBC International": dict(handle="CNBCi", slot="markets", lang="English", funding="Commercial (CNBC)",
                               perspective="YouTube embedding is disabled by the owner",
                               site="https://www.cnbc.com/live-tv/"),
    "Al Mayadeen": dict(handle=None, slot="regional-en", lang="Arabic", funding="Lebanon-based, state-aligned / partisan",
                        perspective="Partisan: aligned with Iran and its allies. Link-out only, not embedded",
                        site="https://www.almayadeen.net/live"),
    "Press TV": dict(handle=None, slot="regional-en", lang="English", funding="Iranian state broadcaster (IRIB)",
                     perspective="State-aligned / partisan. Link-out only, not embedded",
                     site="https://www.presstv.ir/live"),
}

# City cameras, for the picture on the ground. Read through the operator's own channel, not by a fixed video: World Monitor's fixed
# videos for Mecca and Medina had both ended by 25 December 2026. Anonymous relays of city skylines are left out, because nobody
# can say whose camera it is or whether the picture is live.
CAMERAS = {
    "Jerusalem": dict(channel="UCnsR6NZFdu_kOljI3SWiGJw", handle="Mt.ofOlivesPrayerBridge", view="Western Wall",
                      funding="Mt. of Olives Prayer Bridge"),
    "Mecca": dict(channel="UCos52azQNBgW63_9uDJoPDA", handle="SaudiQuranTv", view="Grand Mosque",
                  funding="Saudi Broadcasting Authority"),
    "Medina": dict(channel="UCROKYPep-UuODNwyipe6JMw", handle="SaudiSunnahTv", view="Prophet’s Mosque",
                   funding="Saudi Broadcasting Authority"),
}

VIDEO_ID = re.compile(r'"videoId":"([A-Za-z0-9_-]{11})"')
HANDLE_ID = re.compile(r'"channelId":"(UC[\w-]{22})"')


def iso(now):
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def extract_live(html):
    """Return {'video','channel','live'} from a YouTube /live or channel page.

    YouTube serves `<link rel="canonical" href="undefined">` to scripted
    fetches, so the canonical link is useless. Instead take the most frequent
    "videoId" on the page, and only when the page carries "isLive":true. The
    caller must still confirm the ID with oEmbed and keep it only if live.
    """
    out = {"video": None, "channel": None, "live": False}
    counts = Counter(VIDEO_ID.findall(html))
    live = '"isLive":true' in html
    if counts and live:
        vid, n = counts.most_common(1)[0]
        if n >= 3:
            out["video"] = vid
            out["live"] = True
    ch = Counter(HANDLE_ID.findall(html))
    if ch:
        out["channel"] = ch.most_common(1)[0][0]
    return out


def classify_oembed(status):
    """HTTP status from oEmbed -> embeddable flag (True/False/None=unknown)."""
    if status == 200:
        return True
    if status in (401, 403):
        return False
    return None


def http(url, timeout=20, method="GET", limit=3_000_000):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept-Language": "en"})
    try:
        with open_url(req, timeout=timeout) as r:
            body = read_capped(r, limit) if method == "GET" else b""
            return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, b""


def oembed(video):
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
        f"https://www.youtube.com/watch?v={video}", safe="")
    status, body = http(url, 15)
    title = None
    if status == 200:
        try:
            title = json.loads(body.decode("utf8", "replace")).get("title")
        except Exception:
            pass
    return classify_oembed(status), title


def check_channel(name, meta, prev, now, fetch=http, embed_check=oembed):
    """Build the tv.json entry for one embeddable-candidate channel."""
    entry = {k: meta[k] for k in ("handle", "slot", "lang", "funding", "perspective", "site", "view") if meta.get(k)}
    channel = meta.get("channel") or prev.get("channel")
    video, embeddable, title, live = None, None, None, False
    try:
        status, body = fetch(f"https://www.youtube.com/@{meta['handle']}/live", 20)
        if status == 200:
            found = extract_live(body.decode("utf8", "replace"))
            channel = found["channel"] or channel
            if found["video"]:
                embeddable, title = embed_check(found["video"])
                video, live = found["video"], True
            else:
                embeddable = None  # no live ID found: nothing to confirm
        else:
            raise RuntimeError(f"status {status}")
    except Exception as e:
        print("tv lookup failed:", name, repr(e)[:80], file=sys.stderr)
        # Reuse the previous verified answer only while it is recent.
        pc = parse_ts(prev.get("checkedAt", ""))
        entry["checkFailed"] = True
        if pc and timedelta(0) <= now - pc < KEEP_PREVIOUS and re.fullmatch(r"[\w-]{11}", str(prev.get("video") or ""), re.ASCII):
            video, embeddable, title, live = prev["video"], prev.get("embeddable"), prev.get("liveTitle"), True
            entry["checkedAt"] = prev["checkedAt"]
            entry["stale"] = True
    if channel:
        entry["channel"] = channel
    if video:
        entry["video"] = video
    if title:
        entry["liveTitle"] = title
    entry["live"] = live
    entry["embeddable"] = embeddable
    entry.setdefault("checkedAt", iso(now))
    if name in HLS_ALLOWLIST:
        entry["hls"] = HLS_ALLOWLIST[name]
    return entry


def link_out_entry(meta, now):
    e = {k: meta[k] for k in ("handle", "slot", "lang", "funding", "perspective", "site") if meta.get(k)}
    e.update({"live": False, "embeddable": False, "linkOnly": True, "checkedAt": iso(now)})
    return e


def build(prev_tv, now, fetch=http, embed_check=oembed):
    prev = (prev_tv or {}).get("channels", {})
    channels = {}
    for name, meta in CHANNELS.items():
        channels[name] = check_channel(name, meta, prev.get(name, {}), now, fetch, embed_check)
    for name, meta in LINK_OUT.items():
        channels[name] = link_out_entry(meta, now)
    seen = (prev_tv or {}).get("cameras", {})
    cameras = {name: check_channel(name, meta, seen.get(name, {}), now, fetch, embed_check) for name, meta in CAMERAS.items()}
    for name, meta in CAMERAS.items():
        if cameras[name].get("channel") != meta["channel"]:   # the name now leads to someone else's channel
            cameras[name].update(video=None, live=False, embeddable=None)
    return {"updated": iso(now), "schema": 2, "channels": channels, "cameras": cameras}


def material(tv):
    """tv.json with timestamps removed, to decide whether a rewrite is needed."""
    def strip(e):
        return {k: v for k, v in e.items() if k != "checkedAt"}
    return {kind: {n: strip(e) for n, e in (tv or {}).get(kind, {}).items()} for kind in ("channels", "cameras")}


def main():
    now = datetime.now(timezone.utc)
    try:
        with open(TV_OUT, encoding="utf-8") as source:
            prev = json.load(source)
    except Exception:
        prev = {}
    new = build(prev, now)
    last = parse_ts(prev.get("updated", ""))
    if prev.get("schema") == new["schema"] and material(prev) == material(new) and last and now - last < REWRITE_EVERY:
        print("tv unchanged")
        return 0
    write_json(TV_OUT, new, indent=1)
    live = sum(1 for e in new["channels"].values() if e.get("embeddable") and e.get("video"))
    print(f"tv refreshed: {live} embeddable live channels of {len(new['channels'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
