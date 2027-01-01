#!/usr/bin/env python3
"""Collect MENA headlines from public RSS feeds into data/feed.json (run every 15 minutes by GitHub Actions).
Also refreshes data/tv.json (YouTube channel ids and active live video ids for the live TV wall).
Standard library only. Usage: python scripts/fetch_feeds.py"""
import urllib.error, urllib.request
from collections import defaultdict
from functools import lru_cache
import argparse, hashlib, html, json, math, os, re, sys
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from digest_quality import conflict as headline_conflict, digest_eligible, family, independent_reports, independent_sources, secondary_report, mine_claim, signatures, retrospective_feature
from maritime_incidents import is_incident, leader_conflict, leader_group, location_conflict, summary_matches
from incident_sites import incident_site, site_conflict
from atomic_io import write_json  # noqa: E402
from developments import STAGE_RANK, TITLES, coverage, recognise  # noqa: E402
import claims  # noqa: E402
import key_events  # noqa: E402
import news_index  # noqa: E402
import source_recovery as recovery  # noqa: E402
from theatre_merge import retire  # noqa: E402
from safe_http import (MAX_BODY_BYTES, MAX_DECOMPRESSED_BYTES, FetchError, SafeRedirect, UnsafeURL,  # noqa: E402,F401
                       _public_host, bounded_decompress, build_opener, fetch_bytes, open_url, read_capped)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED_OUT = os.path.join(ROOT, "data", "feed.json")
TV_OUT = os.path.join(ROOT, "data", "tv.json")
UA = "Mozilla/5.0 (compatible; MENARiskTerminal/1.0; +https://github.com)"
KEEP_HOURS = 72
ANALYSIS_HOURS = 336  # think-tank analysis and official notices stay two weeks
MAX_ITEMS = 500
MAX_SLOW = 80
PER_SOURCE = 30
MAX_GN_C3 = 120
PUBLICATION_SKEW = timedelta(minutes=5)
G = "https://news.google.com/rss/search?hl=en-US&gl=US&ceid=US:en&q="

# (source name, url, label, grade[, hours to keep for slower topics])
FEEDS = [
    ("The Guardian", "https://www.theguardian.com/world/middleeast/rss", "global", "B3"),
    ("Haaretz", "https://www.haaretz.com/news-sitemap-content.xml", "regional", "B3"),
    ("Naharnet", "https://www.naharnet.com/tags/lebanon/en/feed.atom", "regional", "C3"),
    ("Egypt Independent", "https://www.egyptindependent.com/feed/", "regional", "C3"),
    ("Egypt Independent", "https://www.egyptindependent.com/category/business/feed/", "business", "C3"),
    ("Jordan News", "https://www.jordannews.jo/rss", "regional", "C3"),
    ("Shafaq News", "https://www.shafaq.com/rss/en", "regional", "C3"),
    ("Mada Masr", "https://www.madamasr.com/en/feed/", "regional", "B3", 96),
    ("Libya Review", "https://libyareview.com/feed/", "regional", "C3"),
    ("Syria Direct", "https://syriadirect.org/feed/", "regional", "C3"),
    ("The Syrian Observer", "https://syrianobserver.com/feed", "regional", "C3"),
    ("Palestine News Network", "https://english.pnn.ps/feed", "regional", "C3"),
    ("IRNA", "https://en.irna.ir/rss", "state", "C3"),
    ("Mehr News", "https://en.mehrnews.com/rss", "state", "C3"),
    ("Yemen Online", "https://yemenonline.info/feed", "regional", "C3"),
    ("Sana'a Center", "https://sanaacenter.org/feed/", "analysis", "C3"),
    ("+972 Magazine", "https://www.972mag.com/feed/", "analysis", "C3"),
    ("The Public Source", "https://thepublicsource.org/feed/", "analysis", "C3"),
    # Publisher-operated English editions. Keep local reporting discoverable even
    # when a Google News bundle is throttled or dominated by a single country.
    ("Arab Times", "https://www.arabtimesonline.com/rssfeed/1/", "regional", "C3"),
    ("News of Bahrain", "https://www.newsofbahrain.com/rss/en.xml", "regional", "C3"),
    ("IraqiNews", "https://www.iraqinews.com/feed/", "regional", "C3"),
    ("Echorouk", "https://www.echoroukonline.com/english/feed", "regional", "C3"),
    ("African Manager", "https://en.africanmanager.com/feed/", "regional", "C3"),
    ("The North Africa Post", "https://northafricapost.com/feed", "regional", "C3"),
    ("Morocco World News", "https://www.moroccoworldnews.com/feed/", "regional", "C3"),
    ("Doha News", "https://dohanews.co/feed/", "regional", "B3"),
    ("Oman Observer", "https://www.omanobserver.om/rssFeed/1", "regional", "C3"),
    # Ynetnews: its own feeds stop for days or months at a time, so it is read through Google News.
    ("GN", G + "site:ynetnews.com+(Iran+OR+Gaza+OR+Lebanon+OR+Hezbollah+OR+Hormuz+OR+Houthi+OR+Syria+OR+Saudi)+when:1d", "aggregator", None),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml", "regional", "B3"),
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/politics/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/business/news.rss", "global", "B2"),
    ("BBC News", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", "global", "B2"),
    ("Financial Times", "https://www.ft.com/middle-east-north-africa?format=rss", "global", "B2"),
    ("Financial Times", "https://www.ft.com/world/mideast?format=rss", "global", "B2"),
    ("France 24", "https://www.france24.com/en/middle-east/rss", "global", "B2"),
    ("Semafor", "https://www.semafor.com/rss.xml", "global", "B3"),
    ("Al-Monitor", "https://www.al-monitor.com/rss", "regional", "B3"),
    ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", "regional", "B3"),
    ("Amwaj.media", "https://amwaj.media/rss", "regional", "B3"),
    ("The New Arab", "https://www.newarab.com/rss", "regional", "C3"),
    ("Sudan Tribune", "https://sudantribune.com/feed/", "regional", "C3"),
    ("Radio Dabanga", "https://www.dabangasudan.org/en/feed", "regional", "B3"),
    ("Kurdistan24", "https://www.kurdistan24.net/en/rss.xml", "regional", "C3"),
    ("IranWire", "https://iranwire.com/en/feed/", "partisan", "C3"),
    ("Libya Herald", "https://libyaherald.com/feed/", "regional", "C3"),
    ("Hurriyet Daily News", "https://www.hurriyetdailynews.com/rss/news", "regional", "C3"),
    ("Hurriyet Daily News", "https://www.hurriyetdailynews.com/rss/economy", "regional", "C3"),
    ("Anadolu Agency", "https://www.aa.com.tr/en/rss/default?cat=middle-east", "state", "C3"),
    ("Anadolu Agency", "https://www.aa.com.tr/en/rss/default?cat=economy", "state", "C3"),
    ("The Jerusalem Post", "https://www.jpost.com/rss/rssfeedsmiddleeastnews.aspx", "regional", "B3"),
    ("The Africa Report", "https://www.theafricareport.com/feed/", "regional", "B3"),
    ("MEED", "https://www.meed.com/countries/gcc/saudi-arabia/rss/feed", "business", "B3", 168),
    ("MEED", "https://www.meed.com/countries/gcc/uae/rss/feed", "business", "B3", 168),
    # Gulf News stays a trusted B3 source. Its section feeds drop lifestyle, sport and technology at source;
    # the relevance gate and URL-path rules do the rest. Section feeds return only the latest few items.
    ("Gulf News", "https://gulfnews.com/stories.rss?section=world", "regional", "B3"),
    ("Gulf News", "https://gulfnews.com/stories.rss?section=uae", "regional", "B3"),
    ("Gulf News", "https://gulfnews.com/stories.rss?section=business", "business", "B3"),
    ("Gulf Business", "https://gulfbusiness.com/feed/", "business", "B3"),
    ("Khaleej Times", "https://www.khaleejtimes.com/stories.rss?section=business", "business", "B3"),
    ("Khaleej Times", "https://www.khaleejtimes.com/stories.rss?section=world", "regional", "B3"),
    ("Khaleej Times", "https://www.khaleejtimes.com/stories.rss?section=uae", "regional", "B3"),
    ("Saudi Gazette", "https://saudigazette.com.sa/rssFeed/74", "regional", "C3"),
    ("Asharq Al-Awsat", "https://english.aawsat.com/feed", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/news/mena/?outputType=xml", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/business/economy/?outputType=xml", "business", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/business/energy/?outputType=xml", "business", "B3"),
    ("Daily News Egypt", "https://www.dailynewsegypt.com/feed/", "regional", "C3"),
    ("EnterpriseAM Egypt", "https://enterpriseam.com/egypt/feed/", "business", "B3"),
    ("EnterpriseAM UAE", "https://enterpriseam.com/uae/feed/", "business", "B3"),
    ("EnterpriseAM KSA", "https://enterpriseam.com/ksa/feed/", "business", "B3"),
    ("Arabian Business", "https://www.arabianbusiness.com/feed", "business", "C3"),
    ("Offshore Energy", "https://www.offshore-energy.biz/feed", "business", "C3"),
    ("OilPrice", "https://oilprice.com/rss/main", "business", "C3"),
    ("Splash247", "https://splash247.com/category/region/middle-east/feed/", "business", "B3"),
    ("gCaptain", "https://gcaptain.com/feed/", "business", "B3"),
    ("Maritime Executive", "https://maritime-executive.com/articles.rss", "business", "B3"),
    ("Seatrade Maritime News", "https://www.seatrade-maritime.com/rss.xml", "business", "B3"),
    ("LNG Prime", "https://lngprime.com/feed/", "business", "C3"),
    ("Breaking Defense", "https://breakingdefense.com/feed/", "business", "B3", 72),
    ("Middle East Eye", "https://www.middleeasteye.net/rss", "partisan", "C3"),
    ("Iran International", "https://www.iranintl.com/en/feed", "partisan", "C3"),
    ("The Spectator Index", "https://bsky.app/profile/spectatorindexen.bsky.social/rss", "aggregator", "C3"),
    ("GN", G + "site:reuters.com+(Iran+OR+Hormuz+OR+Houthi+OR+Gulf+OR+Saudi+OR+Kuwait+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:apnews.com+(Iran+OR+Hormuz+OR+Houthi+OR+Kuwait+OR+Saudi+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:lloydslist.com+when:2d", "aggregator", None),
    ("GN", G + "site:spglobal.com+(oil+OR+Hormuz+OR+OPEC+OR+LNG)+when:2d", "aggregator", None),
    ("GN", G + "site:mees.com+when:7d", "aggregator", None),
    ("GN", G + "(Lebanon+OR+Syria+OR+Hezbollah+OR+Gaza)+when:1d", "aggregator", None),
    ("GN", G + "(Sudan+OR+Libya+OR+Iraq+oil)+when:1d", "aggregator", None),
    # --- Official and international bodies (primary sources) ---
    ("UKMTO", "https://sccd.royalnavy.mod.uk/api/ukmto/all", "official", "A1", 168),
    ("EIA", "https://www.eia.gov/rss/todayinenergy.xml", "official", "A2", 168),
    ("UN News", "https://news.un.org/feed/subscribe/en/news/region/middle-east/feed/rss.xml", "official", "A2"),
    ("UN News", "https://news.un.org/feed/subscribe/en/news/region/africa/feed/rss.xml", "official", "A2"),
    ("UN Press", "https://press.un.org/en/rss.xml", "official", "A2"),
    # Near East bureau releases: sanctions actions, joint statements and calls, straight from the department.
    ("U.S. Department of State", "https://www.state.gov/rss-feed/near-east/feed/", "official", "A2", 168),
    ("OFSI", "https://www.gov.uk/government/organisations/office-of-financial-sanctions-implementation.atom", "official", "A1"),
    ("Arab News", "https://www.arabnews.com/rss.xml", "regional", "B3"),
    ("Gulf Times", "https://www.gulf-times.com/rssFeed/2", "regional", "C3"),
    ("Enab Baladi", "https://english.enabbaladi.net/feed/", "regional", "C3"),
    ("Atlantic Council", "https://www.atlanticcouncil.org/category/blogs/menasource/feed/", "analysis", "B3"),
    ("Crisis Group", "https://www.crisisgroup.org/rss.xml", "analysis", "B2"),
    # CSIS's own feed still answers, with items from 2016, so it is read through Google News as analysis.
    ("GN", G + "site:csis.org+(%22Middle+East%22+OR+Iran+OR+Gulf+OR+Hormuz+OR+Israel+OR+Syria)+when:7d", "analysis", None),
    ("The Cairo Review", "https://www.thecairoreview.com/feed/", "analysis", "B3"),
    # Verified, publisher-operated English RSS feeds for policy, political economy
    # and geopolitical analysis. They are labelled analysis rather than reporting.
    ("ECFR", "https://ecfr.eu/feed/", "analysis", "B3"),
    ("Stimson Center", "https://www.stimson.org/feed/", "analysis", "B3"),
    ("World Politics Review", "https://www.worldpoliticsreview.com/feed/", "analysis", "B3"),
    ("Geopolitical Monitor", "https://www.geopoliticalmonitor.com/feed/", "analysis", "C3"),
    ("Responsible Statecraft", "https://responsiblestatecraft.org/feeds/feed.rss", "analysis", "C3"),
    ("War on the Rocks", "https://warontherocks.com/feed/", "analysis", "C3"),
    ("The Diplomat", "https://thediplomat.com/feed/", "analysis", "C3"),
    ("GN", G + "(site:home.treasury.gov+OR+site:ofac.treasury.gov)+(Iran+OR+Houthi+OR+Hezbollah+OR+Hamas+OR+IRGC+OR+Syria+OR+Iraq+OR+Yemen+OR+UAE+OR+Lebanon+OR+Sudan)+when:7d", "aggregator", None, 168),
    ("GN", G + "site:imf.org+(Middle+East+OR+UAE+OR+Saudi+OR+Egypt+OR+Gulf+OR+Lebanon+OR+Iraq)+when:14d", "aggregator", None, 336),
    # --- Economic statecraft, trade and cross-border capital ---
    ("GN", G + "(sanctions+OR+sanctioned+OR+designated+OR+OFAC+OR+OFSI+OR+%22asset+freeze%22)+(Iran+OR+Houthi+OR+Hezbollah+OR+IRGC+OR+Hamas+OR+Syria+OR+Iraq+OR+Sudan+OR+UAE+OR+Dubai)+when:1d", "aggregator", None),
    ("GN", G + "(%22trade+agreement%22+OR+%22CEPA%22+OR+%22foreign+direct+investment%22+OR+%22capital+controls%22+OR+%22foreign+ownership%22)+(GCC+OR+UAE+OR+Saudi+OR+Qatar+OR+Egypt+OR+Turkey+OR+Morocco+OR+Algeria+OR+Iraq+OR+Jordan)+when:1d", "aggregator", None),
    # --- Shipping, energy, Gulf money ---
    ("GN", G + "(UKMTO+OR+%22Red+Sea%22+OR+Hormuz+OR+%22Bab+el-Mandeb%22+OR+Suez)+(vessel+OR+tanker+OR+ship+OR+shipping+OR+seized+OR+attack)+when:1d", "aggregator", None),
    ("GN", G + "(OPEC%2B+OR+%22OPEC+Plus%22+OR+Aramco+OR+ADNOC+OR+QatarEnergy+OR+%22Gulf+LNG%22)+when:1d", "aggregator", None),
    ("GN", G + "site:argusmedia.com+(Middle+East+OR+Saudi+OR+Iraq+OR+Iran+OR+UAE+OR+Opec+OR+Qatar)+when:3d", "aggregator", None),
    ("GN", G + "(PIF+OR+Mubadala+OR+ADIA+OR+ADQ+OR+%22Qatar+Investment+Authority%22+OR+%22Kuwait+Investment+Authority%22+OR+%22sovereign+wealth+fund%22)+(Saudi+OR+UAE+OR+Qatar+OR+Kuwait+OR+Abu+Dhabi)+when:2d", "aggregator", None, 120),
    ("GN", G + "(Tadawul+OR+%22Dubai+Financial+Market%22+OR+%22Abu+Dhabi+Securities+Exchange%22+OR+%22Gulf+bourses%22+OR+%22Gulf+stocks%22+OR+sukuk+OR+%22Gulf+IPO%22)+when:2d", "aggregator", None),
    # --- Country depth: national outlets the direct feeds miss ---
    # Khaleej Times and Saudi Gazette now come direct. Al Arabiya English stays on Google News (no direct feed
    # is fetched). Zawya has no feed, so it gets its own query and the strictest relevance threshold.
    ("GN", G + "site:english.alarabiya.net+when:1d", "aggregator", None),
    ("GN", G + "site:zawya.com+(sukuk+OR+%22central+bank%22+OR+IPO+OR+Tadawul+OR+ADX+OR+DFM+OR+sanctions+OR+oil)+when:1d", "aggregator", None),
    # One search per Gulf state. A search returns 100 results at most, so a shared query let Qatar and Kuwait crowd
    # out Oman and Bahrain, whose papers publish no working feed of their own. Doha News is read directly.
    ("GN", G + "site:thepeninsulaqatar.com+when:2d", "aggregator", None),
    ("GN", G + "site:kuwaittimes.com+when:2d", "aggregator", None),
    ("GN", G + "site:timesofoman.com+when:2d", "aggregator", None),
    ("GN", G + "site:gdnonline.com+when:2d", "aggregator", None),
    # Bahrain has no usable direct feed: its state agency, and business and security reports from trusted outlets.
    ("GN", G + "site:bna.bh/en+when:2d", "aggregator", None),
    ("GN", G + "Bahrain+(tax+OR+budget+OR+debt+OR+bonds+OR+%22central+bank%22+OR+bourse+OR+Alba+OR+Bapco+OR+parliament+OR+Iran+OR+attack)+when:2d", "aggregator", None),
    ("GN", G + "(site:today.lorientlejour.com+OR+site:jordantimes.com+OR+site:rudaw.net+OR+site:english.ahram.org.eg)+when:1d", "aggregator", None),
    # --- Defence and analysis (slower, deeper) ---
    ("GN", G + "(site:breakingdefense.com+OR+site:thedefensepost.com+OR+site:defensenews.com)+(Iran+OR+Israel+OR+Gulf+OR+Saudi+OR+UAE+OR+Houthi+OR+Yemen+OR+Iraq+OR+Syria+OR+Qatar+OR+Turkey)+when:3d", "aggregator", None),
    ("GN", G + "(site:crisisgroup.org+OR+site:mei.edu+OR+site:washingtoninstitute.org+OR+site:agsi.org+OR+site:carnegieendowment.org+OR+site:ecfr.eu+OR+site:chathamhouse.org+OR+site:atlanticcouncil.org)+(Iran+OR+Gulf+OR+Saudi+OR+UAE+OR+Yemen+OR+Iraq+OR+Syria+OR+Lebanon+OR+Israel+OR+Sudan+OR+Libya+OR+Egypt)+when:7d", "analysis", None),
]
# Only query a mirror after checking its own publisher. Keep these routes
# in the normal catalog so backoff, diagnostics and source limits apply.
FALLBACK_HOSTS = {
    "Sudan Tribune": "sudantribune.com",
    "Arab News": "arabnews.com",
    "Morocco World News": "moroccoworldnews.com",
    "The North Africa Post": "northafricapost.com",
    "Arabian Business": "arabianbusiness.com",
    "Enab Baladi": "english.enabbaladi.net",
    "+972 Magazine": "972mag.com",
    "News of Bahrain": "newsofbahrain.com",
    "Offshore Energy": "offshore-energy.biz",
    "The New Arab": "newarab.com",
}
GN_FALLBACK = {G + f"site:{host}+when:2d": name for name, host in FALLBACK_HOSTS.items()}
FEEDS.extend(("GN", url, "analysis" if name == "+972 Magazine" else "aggregator", None)
             for url, name in GN_FALLBACK.items())
# Guard every publisher whose apparent success could suppress a backup.
TRIGGER_NAMES = set().union(*recovery.TRIGGERS.values())
DIRECT_HOSTS = {f[0]: urlsplit(f[1]).hostname.removeprefix("www.") for f in FEEDS
                if recovery.trigger_name(f) in TRIGGER_NAMES}
DIRECT_HOSTS.update(FALLBACK_HOSTS)
FEEDS.extend(recovery.FEEDS)
# Open Google News searches (no site: filter) return outlets from anywhere. Their results are kept only
# from outlets on this list, so a Ghanaian or US local station cannot slip into a MENA wire.
TRUSTED_OUTLETS = {
    "Reuters", "AP News", "AFP", "Bloomberg", "Financial Times", "The Wall Street Journal", "The New York Times",
    "The Washington Post", "The Guardian", "BBC", "BBC News", "CNN", "Politico", "Axios", "The Economist",
    "Al Jazeera English", "Al-Monitor", "Asharq Al-Awsat", "Arab News", "The National", "Gulf News",
    "Khaleej Times", "Zawya", "Al Arabiya English", "Al Arabiya", "Saudi Gazette", "The Peninsula", "Doha News",
    "Times of Oman", "Gulf Daily News", "Kuwait Times", "Arab Times", "Jordan Times", "L'Orient Today",
    "L'Orient-Le Jour", "Rudaw", "Kurdistan24", "Shafaq News", "The New Arab", "Middle East Eye", "Amwaj.media",
    "Iran International", "IranWire", "Ahram Online", "Daily News Egypt", "Egypt Independent", "Mada Masr",
    "Hurriyet Daily News", "Daily Sabah", "Anadolu Agency", "Anadolu Ajansı", "Libya Herald", "Libya Observer",
    "Sudan Tribune", "Radio Dabanga", "Enab Baladi", "Morocco World News", "The Arab Weekly",
    "The Times of Israel", "Haaretz", "Ynetnews", "The Jerusalem Post", "i24NEWS", "The Defense Post",
    "Breaking Defense", "Defense News", "Lloyd's List", "TradeWinds", "Splash247", "gCaptain", "S&P Global",
    "Argus Media", "MEES", "AGBI", "Arabian Business", "Semafor", "Crisis Group", "Middle East Institute",
    "The Washington Institute", "Atlantic Council", "Carnegie Endowment", "ECFR", "Chatham House", "AGSIW",
    "Stimson Center", "World Politics Review", "Geopolitical Monitor", "Responsible Statecraft", "War on the Rocks", "The Diplomat",
    "U.S. Department of the Treasury", "Treasury", "OFAC", "OFSI", "IMF", "UN News", "OCCRP", "ICIJ",
    "U.S. Department of State", "U.S. Central Command", "UKMTO", "EIA",
}
# Relevant official outlets and specialist trade press for open searches.
TRUSTED_OUTLETS |= {
    "WAM", "Emirates News Agency", "Saudi Press Agency", "QNA", "Gulf Today", "Gulf Business",
    "Forbes Middle East", "Sharjah24", "EnterpriseAM", "Asharq Business",
    "TheBanker.com", "The Banker", "Investing.com", "Energy Intelligence",
    "Upstream", "Rigzone", "Offshore Energy", "Seatrade Maritime News", "Safety4Sea", "Windward", "Ambrey",
    "Middle East Economic Digest", "MEED", "Fitch Ratings", "Moody's", "S&P Global Ratings", "DW", "DW.com",
    "Oman Observer", "Naharnet", "Global Trade Review", "Upstream Online",
    "Gulf Times", "Arab News", "Al Bawaba", "Iraqi News Agency", "Kurdistan24", "Shafaq News", "Egypt Today",
    "Hellenic Shipping News", "Maritime Executive", "Libya Review", "LNG Prime", "Bahrain News Agency", "TradeArabia",
}
OFFICIAL = {"U.S. Department of the Treasury", "Treasury", "IMF", "UN News", "OFAC", "OFSI",
            "U.S. Department of State", "U.S. Central Command", "UKMTO", "EIA"}
# Headline-only Google News index links to Tier-1 outlets inherit B reliability but are credibility-capped at 3 (B3).
RELIABLE = {
    "Reuters": "B3", "AP News": "B3", "Associated Press": "B3",
    "Lloyd's List": "B3", "S&P Global": "B3", "Bloomberg": "B3", "Bloomberg.com": "B3",
    "Asharq Al-Awsat": "B3", "ASHARQ AL-AWSAT English": "B3", "Arab News": "B3",
    "The National": "B3", "Al-Monitor": "B3", "MEES": "B3",
    "The Times of Israel": "B3", "Times of Israel": "B3", "The Jerusalem Post": "B3",
    "Financial Times": "B3", "The Wall Street Journal": "B3", "The New York Times": "B3", "The Guardian": "B3",
    "The Washington Post": "B3", "AFP": "B3", "Khaleej Times": "B3", "Zawya": "B3", "L'Orient Today": "B3",
    "Argus Media": "B3", "Lloyd's List": "B3", "Crisis Group": "B3", "Middle East Institute": "B3",
    "The Washington Institute": "B3", "Carnegie Endowment": "B3", "Chatham House": "B3", "ECFR": "B3", "CSIS": "B3",
    "Atlantic Council": "B3", "AGSIW": "B3", "Breaking Defense": "B3", "Defense News": "B3",
    "Stimson Center": "B3", "World Politics Review": "B3", "Geopolitical Monitor": "C3",
    "Responsible Statecraft": "C3", "War on the Rocks": "C3", "The Diplomat": "C3",
    "U.S. Department of the Treasury": "A1", "Treasury": "A1", "OFAC": "A1", "OFSI": "A1", "IMF": "A2", "UN News": "A2",
    "U.S. Department of State": "A2", "U.S. Central Command": "A2", "UKMTO": "A1", "EIA": "A2",
}
SRC_ALIAS = {
    "Arab Times Kuwait": "Arab Times", "Iraqi News": "IraqiNews",
    "North Africa Post": "The North Africa Post", "Echorouk Online": "Echorouk",
    "International Monetary Fund | IMF": "IMF",
    "Crude Oil Prices Today | OilPrice.com": "OilPrice",
    "www.thenationalnews.com": "The National",
    "Al Jazeera": "Al Jazeera English",
    "www.mees.com": "MEES",
    "ASHARQ AL-AWSAT English": "Asharq Al-Awsat",
    "Times of Israel": "The Times of Israel",
    "Associated Press": "AP News",
    "Bloomberg.com": "Bloomberg",
    "Fana News -": "Fana News",
    "Al Arabiya English": "Al Arabiya English", "english.alarabiya.net": "Al Arabiya English",
    "The Peninsula Qatar": "The Peninsula", "Gulf Daily News Online": "Gulf Daily News", "GDN Online": "Gulf Daily News",
    "L'Orient Today": "L'Orient Today", "L’Orient Today": "L'Orient Today", "Ahram Online - Ahram Online": "Ahram Online",
    "Hürriyet Daily News": "Hurriyet Daily News", "Enab Baladi English": "Enab Baladi",
    "CSIS | Center for Strategic and International Studies": "CSIS", "Center for Strategic and International Studies": "CSIS",
    "International Crisis Group": "Crisis Group", "Crisis Group | International Crisis Group": "Crisis Group",
    "The Washington Institute for Near East Policy": "The Washington Institute", "Middle East Institute (MEI)": "Middle East Institute",
    "Carnegie Endowment for International Peace": "Carnegie Endowment", "European Council on Foreign Relations": "ECFR",
    "Arab Gulf States Institute in Washington": "AGSIW", "Arab Gulf States Institute - AGSI": "AGSIW", "Argus": "Argus Media", "Lloyd's List Intelligence": "Lloyd's List",
    "Treasury (.gov)": "U.S. Department of the Treasury", "Home (.gov)": "U.S. Department of the Treasury",
    "fatf-gafi.org": "FATF", "IMF eLibrary": "IMF", "International Monetary Fund": "IMF", "UN News": "UN News",
    "Reuters.com": "Reuters", "The Guardian US": "The Guardian", "WSJ": "The Wall Street Journal",
    "Anadolu Ajansı": "Anadolu Agency", "Asharq Al-Awsat - English": "Asharq Al-Awsat",
    "Asharq Al-Awsat English": "Asharq Al-Awsat", "english.aawsat.com": "Asharq Al-Awsat",
    "khaleejtimes.com": "Khaleej Times", "gulfnews.com": "Gulf News", "zawya.com": "Zawya",
    "Jerusalem Post": "The Jerusalem Post", "JPost": "The Jerusalem Post", "jpost.com": "The Jerusalem Post",
    "Kurdistan24 English": "Kurdistan24", "IranWire | English": "IranWire", "Libya Herald (English)": "Libya Herald",
    "Hurriyet Daily News (English)": "Hurriyet Daily News", "Hellenic Shipping News Worldwide": "Hellenic Shipping News",
    "Saudi Gazette (English)": "Saudi Gazette", "Splash 247": "Splash247", "splash247.com": "Splash247",
    "Office of Foreign Assets Control": "OFAC", "Office of Financial Sanctions Implementation": "OFSI",
    "International Monetary Fund": "IMF", "Welcome to the United Nations": "UN News",
    "Qatar news agency": "QNA", "Qatar News Agency": "QNA", "Global Trade Review (GTR)": "Global Trade Review",
    "وكالة أنباء البحرين": "Bahrain News Agency", "bna.bh": "Bahrain News Agency", "Trade Arabia": "TradeArabia",
    "The Legal 500": "Legal 500", "www.wam.ae": "WAM", "Emirates News Agency - WAM": "WAM", "AFP.com": "AFP", "DW.com": "DW", "MEED": "Middle East Economic Digest",
    "The Banker": "TheBanker.com", "Gulf Business Magazine": "Gulf Business", "Forbes Middle East English": "Forbes Middle East",
}
STATE = {
    "WAM", "Emirates News Agency", "QNA", "Sharjah24", "Tehran Times", "Press TV", "PressTV", "IRNA", "Mehr News", "Tasnim News Agency",
    "Fars News Agency", "وكالة الأنباء السعودية", "Saudi Press Agency", "Anadolu Agency", "Bahrain News Agency",
}
PARTISAN = {"Middle East Eye", "Iran International", "IranWire", "thecradle.co"}
# Outlets whose headlines are mostly press releases, protocol and trade-press filler. They must clear a higher
# relevance score (4 instead of 3). Gulf News and Khaleej Times are trusted and keep the default: their
# noise is removed by section feeds and URL-path rules instead.
STRICTEST = {"Gulf Times", "The Peninsula", "Daily News Egypt", "Hellenic Shipping News", "Splash247",
             "Maritime Executive", "WAM", "Sharjah24", "Gulf Today", "Forbes Middle East", "Zawya", "Bahrain News Agency",
             "The Spectator Index"}
SECONDARY_AGGREGATORS = {"The Spectator Index"}


def is_secondary_aggregator(row):
    src = (row.get("source") or "").replace(" (via Google News)", "")
    return row.get("label") in {"osint", "social"} or src in SECONDARY_AGGREGATORS or (
        row.get("label") == "aggregator" and not str(row.get("source") or "").endswith(" (via Google News)")
    )

BLOCKED_SRC = re.compile(
    r"\b(Facebook|Instagram|TikTok|YouTube|Reddit|Pinterest|MSN|Yahoo|AOL|Barchart\.com|KRDO|NL Times|Muslim Network TV|Vietnam\.vn|Daily Sun|livetube\.tv|debuglies\.com|Cineuropa|Kursiv Media|WGAL|ABC27)\b|巴士的報|联合早报",
    re.I,
)
FINANCIAL_SUPERVISOR = re.compile(
    r"\b(?:DFSA|FSRA|QFCRA|CBUAE|SAMA|Dubai Financial Services Authority|Financial Services Regulatory Authority|Qatar Financial Centre Regulatory Authority|Capital Markets? Authority|Securities and Commodities Authority|Central Bank of (?:the UAE|Bahrain|Qatar)|Saudi Central Bank|Qatar Central Bank|UAE Central Bank)\b", re.I,
)
SUPERVISORY_ACTION = re.compile(
    r"\b(?:fin(?:e|es|ed)|penalt(?:y|ies)|censur\w*|enforcement|licen[cs]\w*|authori[sz]\w*|consult\w*|rulebook|guidance|sandbox|supervis\w*|prudential|compliance|warning|audit\w*|sanction\w*|revok\w*|suspend\w*)\b", re.I,
)
ROUTINE_COMPLIANCE = re.compile(
    r"\b(?:AML|CFT|KYC|anti[- ]money laundering|money laundering|terrorist financing|know your customer|FATF|MENAFATF|financial crime|compliance (?:officers?|failures?|requirements?|updates?)|capital requirements?|jurisdiction clause|investment fraud|Ponzi scheme\w*)\b", re.I,
)
DISCIPLINARY_ACTION = re.compile(
    r"\b(?:fin(?:e|es|ed)|penalt(?:y|ies)|censur\w*|enforcement action|revok\w*|suspend\w*)\b", re.I,
)
ECONOMIC_STATECRAFT = re.compile(
    r"\b(?:OFAC|OFSI|(?:US|U\.S\.|UK|U\.K\.|UN|EU)\s+(?:economic\s+)?sanctions|export controls?|asset freez\w*|shadow (?:fleet|banking)|sanctions evasion)\b", re.I,
)
STRATEGIC_ECONOMICS = re.compile(
    r"\b(?:(?:caps?|limits?|restricts?) cash (?:transactions|payments)|capital (?:controls?|flows?)|cross[- ]border (?:capital|payments?|settlement|investment|trade)|foreign (?:direct investment|ownership|investment access)|market access|trade agreement|interest rates?|(?:policy|benchmark|key) rates?|free zones?.{0,85}(?:mainland|onshore)|(?:DIFC|ADGM|financial firms).{0,85}(?:operate|business|settle).{0,45}(?:mainland|onshore|dirham))\b", re.I,
)


def editorial_keep(title, source=""):
    """Keep strategic statecraft and economic changes when a regulator is also named."""
    if source == "Sudan Tribune" and re.search(r"named to .{0,70}most influential .{0,40}list", title, re.I):
        return False
    supervisory_source = FINANCIAL_SUPERVISOR.search(source)
    supervisory_title = FINANCIAL_SUPERVISOR.search(title) or re.search(r"\b(?:ADGM|DIFC)\b", title, re.I)
    if (supervisory_source or supervisory_title) and DISCIPLINARY_ACTION.search(title):
        return False
    # Local crime roundups often contain "arrest" or "seizure". Do not
    # mistake them for strategic security developments.
    if re.search(r"\b(?:reckless driving|stolen vehicles?|drug cases?|bank card fraud|security campaign targeting .{0,20}farms|"
                 r"wanted (?:suspects?|persons?|individuals)|(?:visa|residency|residence|labou?r law) violators?)\b",
                 title, re.I) and not (PUBLIC_DANGER.search(title) or ECONOMIC_STATECRAFT.search(title)):
        return False
    if ECONOMIC_STATECRAFT.search(title):
        return True
    if ROUTINE_COMPLIANCE.search(title) or ROUTINE_COMPLIANCE.search(source):
        return False
    if STRATEGIC_ECONOMICS.search(title):
        return True
    return not (supervisory_source or (supervisory_title and SUPERVISORY_ACTION.search(title)))


def reader_safe_title(title):
    """Whether a headline is safe to present verbatim to an English reader. Paid placements are never news."""
    return bool(title and not NON_ENGLISH_SCRIPT.search(title) and not SPONSORED.search(title))


SPONSORED = re.compile(
    r"\b(?:sponsored content|sponsored|advertorial|partner content|paid (?:post|content))\s*$"
    r"|\s[-|\u2013\u2014:]\s*(?:sponsored|advertising|advertorial|partner content|paid (?:post|content))\b", re.I)

# Explainers, profiles, obituaries, heritage, holiday features and newsletters are not news events. They are dropped
# from the wire (think-tank and analysis items keep their own question headlines; see wire_noise).
WIRE_NOISE = re.compile(
    r"^(?:what (?:is|are|was|we know)|who (?:is|are|was)|explainer|explained|profile|obituary|in (?:pictures|photos)|"
    r"watch|video|listen|podcast|quiz|timeline|today on\b|trending middle east\b|in the news today\b|"
    r"(?:morning|evening|daily) wrap\b)\b[:\s]?"
    r"|\b(?:what to know|all you need to know|everything (?:you need to|we) know|what we know(?: so far)?|explained)\s*[:?.]?\s*$"
    r"|^FirstFT\b|\bnewsletter\b|^(?:world )?news in brief\b|^(?:morning|evening|weekend|daily) (?:brief|briefing|edition)\b"
    r"|\b(?:unearthed|archaeolog\w*|excavat\w*|medieval|ancient (?:city|tomb|temple|church|site)|fossils?)\b"
    r"|\b(?:hanukkah|christmas (?:tree|market|lights?|eve)|diwali|candle[- ]lightings?)\b"
    r"|\b(?:flying taxis?|air taxis?)\b|\bmilitary spectacle\b",
    re.I)
PODCAST_SUMMARY = re.compile(r"^\s*(?:Today on Trending Middle East\b|Welcome to .{0,50}\bpodcast\b)", re.I)
OBITUARY = re.compile(r"\b(?:dies|died|passes away|passed away|laid to rest)\b", re.I)


# Explainers, profiles, timelines and question headlines are not events, but they are useful background. They leave the
# wire and go to Research under "Explainers and background" instead of being dropped.
BACKGROUND = re.compile(
    r"^(?:what (?:is|are|was|we know)|who (?:is|are|was)|explainer|explained|profile|timeline)\b[:\s]"
    r"|\b(?:what to know|all you need to know|everything (?:you need to|we) know|what we know(?: so far)?|explained)\s*[:?.]?\s*$",
    re.I)
BACKGROUND_HOURS = 72
BACKGROUND_MAX = 30


def wire_background(title, label=""):
    """True for a headline that is background rather than news: an explainer, a profile, a timeline or a question
    from a news outlet. Obituaries, holiday features, newsletters and heritage pieces are not background."""
    t = (title or "").strip()
    if not t or not wire_noise(t, label):
        return False
    if BACKGROUND.search(t):
        return True
    hard = WIRE_NOISE.search(t) or (OBITUARY.search(t) and not STRONG.search(t))
    return not hard and t.endswith("?") and label not in ("analysis", "official")


def background_row(item):
    """A Research row for an explainer taken off the wire."""
    published = item.get("publishedAt") or item.get("t") or ""
    return {"title": item.get("title", ""), "org": re.sub(r"\s*\(via Google News\)$", "", item.get("source", "")),
            "url": item.get("url", ""), "date": published[:10], "publishedAt": published,
            "kind": "Explainer", "label": "background", "theatre": item.get("theatre", ""),
            "topics": [item["tag"]] if item.get("tag") and item.get("tag") != "Other" else [], "summary": ""}


def merge_background(new, old, now):
    """Keep explainers for BACKGROUND_HOURS, newest first, one row per title, at most BACKGROUND_MAX rows."""
    cut = now - timedelta(hours=BACKGROUND_HOURS)
    seen, out = set(), []
    for row in sorted(list(new) + list(old), key=lambda r: r.get("publishedAt", ""), reverse=True):
        key = title_key(row.get("title", ""))
        stamp = to_utc(row.get("publishedAt"))
        if not key or key in seen or not stamp or stamp < cut or not wire_background(row.get("title", "")):
            continue
        seen.add(key)
        out.append(row)
    return out[:BACKGROUND_MAX]


PITCH_INCIDENT = re.compile(r"\b(?:pitch[- ]inva(?:sions?|ders?)|invad(?:e[sd]?|ing) (?:the |a )?(?:football |soccer |cricket )?pitch)\b", re.I)
PUBLIC_DANGER = re.compile(r"\b(?:kill\w*|injur\w*|dead|attack\w*|bomb\w*|massacre|strike[s]?|missiles?|shoot\w*|gunfire|troops|airstrikes?|stampede|blast\w*|explosion\w*)\b", re.I)


# In a match report "strikes", "attack" and "shoot" are play; only words for real harm keep the headline.
MATCH_REPORT = re.compile(r"^(?:football|soccer|cricket|tennis)\s*:|\b(?:Pro League|ADNOC Pro|Super Cup|Champions League)\b", re.I)
MATCH_DANGER = re.compile(r"\b(?:kill\w*|injur\w*|dead|deaths?|dies|died|bomb\w*|massacre|missiles?|drones?|gunfire|gunm[ae]n|troops|airstrikes?|air strikes?|stampede|blast\w*|explosion\w*)\b", re.I)


def sports_feature(title):
    return bool(PITCH_INCIDENT.search(title) and not PUBLIC_DANGER.search(title)
                or MATCH_REPORT.search(title) and not MATCH_DANGER.search(title))


def wire_noise(title, label=""):
    """True for a headline that is a feature rather than an event: explainers, profiles, obituaries, heritage,
    holiday pieces and newsletters. Question headlines are dropped too, except from analysis and official sources."""
    t = (title or "").strip()
    if not t:
        return True
    if re.fullmatch(r"(?:[a-z]+(?:-[a-z]+)*[- ]\d{1,2}[- ]?\d{1,2}[- ]?\d{4}|[a-z]+|(?:defen[cs]e|business|politics) - [a-z]+)", t, re.I):
        return True
    if sports_feature(t) or WIRE_NOISE.search(t):
        return True
    if OBITUARY.search(t) and not STRONG.search(t):
        return True
    return t.endswith("?") and label not in ("analysis", "official")


# Country, institution and actor names only. A Gulf city name or the bare word "Gulf" is not relevance on its own
# (see CITY_ANCHOR and relevance_keep). KW is still used for the supervisory and legacy path checks.
KW = re.compile(
    r"\b(Iran|Iranian|Tehran|Hormuz|Houthi|Yemen|Red Sea|Saudi|Aramco|UAE|Emirat\w*|ADNOC|Qatar|QatarEnergy|Kuwait|Oman|Bahrain|GCC|Egypt|Suez|Misr|EGX|EGP|CBE|TASI|ADX|DFM|SAMA|QCB|CBUAE|SABIC|Israel\w*|Gaza|Palestin\w*|Lebanon|Hezbollah|Syria|Iraq|Kurd\w*|Turkey|Turkish|Erdogan|Libya|Sudan|Jordan|OPEC|Brent|LNG|tanker|PIF|Tadawul|sukuk|Morocco|Algeria|Tunisia|Somalia|Somaliland|Ethiopia|Eritrea|Djibouti|Mideast|Middle East|CENTCOM|UKMTO|blockade|DFSA|FSRA|ADGM|DIFC|QFCRA|MENAFATF|Capital Market Authority|Mubadala|ADIA|ADQ|QIA)\b",
    re.I,
)
INFRASTRUCTURE_ASSET = re.compile(r"\b(?:airport|railway|rail link|desalination|wastewater|power grid|solar plant)\b", re.I)
INFRASTRUCTURE_DECISION = re.compile(r"\b(?:tender\w*|bids?|contracts?|project financ\w*|prequalif\w*|awards?)\b", re.I)


def infrastructure_decision(title):
    return bool(INFRASTRUCTURE_ASSET.search(title) and INFRASTRUCTURE_DECISION.search(title))


# A court decision can mention hundreds of casualties from the underlying
# incident. Keep the new decision, but do not issue a fresh strike alert.
LEGAL_ACTION = re.compile(
    r"\b(?:indict\w*|arrests?|arrested|detained|warrants?|legal action|charged|sentenc\w*|convict\w*|trial|verdict|prosecution)\b", re.I)
PRIOR_INCIDENT = re.compile(
    r"\b(?:over|for|in|into|to|after|of|from|following)\b.{0,65}\b(?:blasts?|explosions?|attacks?|bombings?|assassination|massacre)\b"
    r"|\b(?:19|20)\d{2}\b.{0,35}\b(?:blasts?|explosions?|attacks?|bombings?|assassination|massacre)\b"
    r"|\b(?:blast|explosion|attack|bombing|assassination|massacre) (?:indictment|trial|verdict|case)\b", re.I)


def judicial_followup(title):
    legal = LEGAL_ACTION.search(title)
    if not legal:
        return False
    prior = PRIOR_INCIDENT.search(title)
    # Do not suppress an attack on a court or arrests reported alongside a new strike.
    if re.search(r"\b(?:kills?|wounds?|strikes?|hits?|attacks?)\b", title[:legal.start()], re.I):
        return False
    return bool(prior or re.search(r"\barrest warrants?\b", title, re.I))


ROAD_INCIDENT = re.compile(
    r"\b(?:(?:bus|truck|lorry|vehicle|car|van|road|traffic|highway|motorway)(?:[- ](?:bus|truck|lorry|car|van))?\s+"
    r"(?:collision|crash(?:es)?|accident|pile-?up)|(?:road|highway|street)\s+accident|"
    r"(?:lorry|bus|truck)\s+(?:hits|collides with|crashes into)\s+(?:a\s+)?(?:bus|truck|lorry|car|van))\b",
    re.I,
)
CIVIL_DISASTER = re.compile(
    r"\b(?:(?:building|storey|story|roof|bridge|wall|mine|shaft|tunnel|crane)\s+(?:partially\s+)?collaps\w*|"
    r"miners?\s+(?:killed|trapped|dead|die)\b.{0,35}\b(?:collapse|shaft|mine)|industrial\s+accident)\b",
    re.I,
)
ATTACK_CONTEXT = re.compile(r"\b(?:airstrike|drone|attack|missile|bomb|ramming|gunfire|ambush|shelling|strike[sd]?)\w*\b", re.I)


def road_incident(title):
    return bool(ROAD_INCIDENT.search(title or "") and not ATTACK_CONTEXT.search(title or ""))


def civil_disaster(title):
    return bool(CIVIL_DISASTER.search(title or "") and not ATTACK_CONTEXT.search(title or ""))


def report_tag(title, desc):
    if road_incident(title) or civil_disaster(title):
        return "Humanitarian"
    if judicial_followup(title):
        return "Politics"
    # Commodity words can otherwise route food exports to crude markets
    # and air cargo to the maritime desk.
    tag = classify_scored(title, desc, TAGS, "Other")
    if tag == "Shipping" and re.search(r"\bgas transit\b", title, re.I):
        return "Energy"
    # "Port blast" in Lebanese headlines is the 2020 Beirut explosion and its trial, not a maritime incident.
    if tag == "Shipping" and re.search(r"\bport (?:blast|explosion)\b", title, re.I) and re.search(
            r"\b(?:Beirut|Leban\w*|Aoun|Diab|2020)\b", title, re.I):
        return "Politics"
    if tag in {"Energy", "Shipping", "Other"} and re.search(
            r"\b(?:olive|palm|sunflower|cooking|vegetable) oil\b|\bair freight\b", title, re.I):
        return "Markets"
    return "Markets" if infrastructure_decision(title) else tag


# The terminal is English reader-facing. We do not machine-translate a headline:
# a translation can introduce an untraceable claim. Direct feeds are selected from
# English publishers; this guard rejects non-Latin-script titles that leak through
# an aggregator or a changed publisher feed.
NON_ENGLISH_SCRIPT = re.compile(r"[\u0400-\u052f\u0590-\u05ff\u0600-\u06ff\u0700-\u074f\u0780-\u07bf\u3040-\u30ff\u3400-\u9fff\ua000-\ua4cf\uac00-\ud7af]")
GENERIC_HEADLINE = re.compile(
    r"(?:(?:morning|evening|afternoon|daily|midday|news) (?:briefing|recap|roundup)|welcome|good morning|good evening|closing summary|latest updates|War on Gaza - War on Gaza|.* - Presidential Elections \d{4})[.!]?"
    # A topic page or a file name rather than a story: "Iraq", "Benjamin Netanyahu", "sna-iran-16112019".
    # Two words that report something ("Hormuz closed", "Khamenei dead") are a story.
    r"|(?!\S+ (?:\w{2,}(?:ed|ing)|dead|dies|shut|hit|struck|burns|falls|collapses|resigns|reopens?|strikes?|attacks?)\b)\S+(?: \S+)?"
    r"|[\w-]+-\d{8}\b|\w+ \d\d?-\d\d?-20\d\d",
    re.I,
)
# Cheap title-only pre-filter. The real gate is relevance_keep(); this list is used by off_topic() for the
# offline fallback and is overridden by EXCEPTION terms. Every term is word-bounded so ordinary news words
# ("awarded", "filming", "sale of a stake", "discount rate") are not caught.
NOISE = re.compile(
    r"boat show|air ?show|\bfestivals?\b|celebrat\w*|fashion|recipe|football|soccer|cricket|tennis|\bgolf\b|basketball|\bFIBA\b|\bNBA\b|Gilas|halftime|playoffs|tournament|championship|World Cup qualifier|Formula 1|\bF1\b|Grand Prix|\bconcerts?\b|\bfilms?\b|\bmovies?\b|cinema|theatre review|^Review:|Sherlock Holmes|mahjong|luxury|\bvillas?\b|penthouse|restaurant|Black Friday|White Friday|\bsale\b(?! of)|\bdiscount(?:s|ed)?\b(?! rate)|wedding|horoscope|weather|lifestyle|celebrity|influencer|tourism campaign|perfume|real estate launch|property launch|lottery|raffle|black-point|safe driving|smoke-free|yacht|SailGP|sailing|regatta|Pro League|Premier League|Champions League|\bstriker\b|goalkeeper|entertainer|visits .{0,40}(show|exhibition|stand|pavilion)",
    re.I,
)

# Every person, place or body that lets a headline through STATE_ANCHOR must also be filed here, or its story lands in
# the Gulf fallback (a test checks this). Update both when an office changes hands.
# When two theatres are named equally often the first in this list wins, so it runs from the place where things happen
# to the capital that acts or comments: a strike by Israel in Lebanon is filed under Lebanon, an Iranian one in Iraq
# under Iraq.
THEATRES = [
    ("hormuz", r"\b(Hormuz|Khasab|Musandam|Fujairah|Khor Fakkan|Ras Laffan|Gulf of Oman)\b"),
    ("redsea", r"\b(Houthi\w*|Ansar Allah|Red Sea|Bab el-Mandeb|Bab al-Mandab|Yemen\w*|Sanaa|Taiz|Marib|Hod[ei]+dah?|Hajjah|Saada|Mukalla|Socotra|Shabwa|Hadh?ramaw?t|Ja?izan|Jazan|Yanbu|Aden|Suez|Djibouti|Eritrea\w*)\b"),
    ("iraq", r"\b(Iraq\w*|Baghdad|Kurdistan Region|KRG|KRI|KDP|PUK|Peshmerga|Erbil|Sulaymaniyah?|Halabja|Khor Mor|Basrah?|Kirkuk|Mosul|Najaf|Karbala|Anbar|Kata['’]?ib|Hezbollah Brigades|Jurf al-\w+|PMF)\b"),
    ("iran", r"\b(Iran\w*|Tehran|IRGC|Khamenei|Araghchi|Baghaei|[GQ]halibaf|Pezeshkian|Isfahan|Natanz|Fordow|Arak|Bushehr|Zahedan|Tabriz|Mashhad|Bandar Abbas|Kharg)\b"),
    ("lebanon", r"\b(Leban\w*|(?<!Kataib )(?<!Kata['’]ib )Hezbollah(?! Brigades)|Beirut|UNIFIL|Litani|Aoun|Berri|Bekaa|Syria\w*|Damascus|Aleppo|Homs|Hama|Tartus|Suwa[iy]da|Sweida|Deir ez-Zor|Raqqa|SDF|Idlib|Latakia|Daraa|Quneitra|Sharaa|Rojava|Western Kurdistan|Golan Heights|(?:the|occupied) Golan)\b"),
    ("levant", r"\b(Israel\w*|Gaza|West Bank|Netanyahu|Eisenkot|Ben[- ]Gvir|Smotrich|Jerusalem|Tel Aviv|Haifa|Eilat|Dimona|Ben Gurion|Jenin|Nablus|Hebron|Ramallah|Tulkarm|Khan Younis|Rafah|King Abdullah|IDF|Knesset|UNRWA|Jordan\w*|Amman|Hamas|Palestin\w*|Cyprus|Eastern Mediterranean|Leviathan|Karish|EastMed)\b"),
    # RSF is also an IMF facility and Reporters Without Borders.
    ("sudan", r"\b(Sudan\w*|Khartoum|(?<!IMF )RSF(?!.*- Economy\b)(?! (?:loans?|arrangement|facility|funding|programme|program|review|index|report)\b)|SAF|Darfur|Kordofan|El[- ]Fasher|El[- ]Obeid|Omdurman|Port Sudan)\b"),
    ("turkey", r"\b(Turkey|Turkish|T[uü]rkiye|Erdo[gğ]an|Fidan|Ankara|Istanbul|Diyarbakir|DEM Party|PKK|lira)\b"),
    ("libya", r"\b(Libya\w*|Tripoli|Benghazi|Misrata|Tobruk|Sirte|Derna|Sabha|Haftar|NOC|Morocc\w*|Algeri\w*|Tunisi\w*|Western Sahara|Rabat|Algiers|Tunis|Sonatrach|Polisario)\b"),
    ("nile", r"\b(Egypt\w*|Cairo|Sisi|Abdelatty|Nile|GERD|Aswan|Sinai|Somali\w*|Ethiopia\w*|Tigray|Al[- ]Shabaab|Addis Ababa|Mogadishu)\b"),
    # A Gulf state, institution or capital qualifies. The bare words Dubai, Abu Dhabi and Gulf do not on their own.
    ("gulf", r"\b(OPEC\+?|Brent|oil quota|production ceiling|output cut|crude price|oil price|Saudi\w*|Riyadh|Jeddah|Mohammed bin Salman|MBS|NEOM|Ras Tanura|Abqaiq|Dhahran|Aramco|PIF|Tadawul|SAMA|UAE|Emirat\w*|ADNOC|ADX|DFM|CBUAE|DIFC|DFSA|ADGM|FSRA|Jebel Ali|Mubadala|ADIA|ADQ|Qatar\w*|Doha|Al[- ]Udeid|QIA|Kuwait\w*|Mina Al[- ]Ahmadi|Oman\w*|Muscat|Sultan Haitham|Duqm|Bahrain\w*|Manama|GCC|sukuk|Gulf (?:states|countries|Arab|Cooperation|economies|markets|stocks|bourses|banks|allies|airlines|oil|exports))\b"),
]
# Read only when a headline names none of the theatres above. A Moroccan nuclear expert is not an Iran story, Kurds live
# in four countries, and a tanker hit "in the Middle East" is about the Gulf approaches.
THEATRE_FALLBACK = [
    ("iran", r"\bnuclear\b"),
    ("iraq", r"\bKurd\w*"),
    ("hormuz", r"\b(?:Arabian|Persian) Gulf\b|\bGulf shipping\b"
               r"|^(?=.*\b(?:Middle East|Mideast|Gulf)\b)(?=.*\b(?:tankers?|ships?|shipping|vessels?|carriers?)\b)"
               r"(?=.*\b(?:attack\w*|struck|hit|ablaze|damaged)\b)"),
]
# Topic tags. Internal keys stay stable for stored data; the front end shows Conflict as Security, Shipping as
# Maritime and Markets as Macro and markets. There is no catch-all: an item that fits no topic is "Other" and the
# Signal view leaves it out.
TAGS = [
    ("Conflict", r"\b(strike\w*|attack\w*|missile\w*|drone (?:strike|attack)s?|drones? (?:hit|struck|intercepted)|kill\w*|war\b|military|clash\w*|troops|bomb\w*|raid\w*|IDF|IRGC|UNIFIL|peacekeeper\w*|disarm\w*|casualt\w*|hostage\w*|intercept\w*|shelling|airspace|spy|espionage|navy|armed|fighter\w*|insurgent\w*|air defen[cs]e\w*|offensive\w*|heavy losses|mercenar\w*|militia\w*|settlers?|settler violence|smuggl\w*|security forces|Gaza force|stabili[sz]ation force|ISF|scorched earth|insurgency|ambush\w*)\b"),
    ("Shipping", r"\b(tanker\w*|shipping|vessel\w*|freight|port\b|ports\b|ships?\b|maritime|container\w*|transits?|transiting|rerout\w*|war-risk|convoy|escort|Hormuz|Bab el-Mandeb|Suez|strait)\b"),
    ("Sanctions", r"\b(sanction\w*|OFAC|OFSI|blockade|Treasury|designat\w*|embargo|export control\w*|blacklist\w*|asset freeze|shadow bank\w*|illicit financ\w*|general licen[cs]e|sanctions evasion)\b"),
    ("Energy", r"\b(oil\b|gas\b|LNG|refiner\w*|OPEC\+?|crude|Brent|Aramco|ADNOC|Sonatrach|pipeline\w*|energy|petrochemical\w*|barrels|mb/d|quota|fuel\w*|electricity|power (?:plant|grid|station)s?|West Qurna|oilfields?)\b"),
    ("Markets", r"\b(stock\w*|bond\w*|sukuk|IPO\w*|bank\w*|econom\w*|GDP|inflation|currency|devaluat\w*|reserves|deficit|debt|CDS|rating\w*|IMF|invest\w*|fund\w*|SWF|PIF|Mubadala|ADIA|QIA|Tadawul|ADX|DFM|market\w*|budget|fiscal|deal\w*|billion|million|capital controls?|trade agreement|tariffs?|foreign ownership|financial free zones?|interest rates?|rate (?:hikes?|cuts?)|borrowing costs)\b"),
    ("Humanitarian", r"\b(famine|hunger|starv\w*|displace\w*|refugee\w*|humanitarian|aid (?:trucks?|convoys?|access|agenc\w*)|flood\w*|cholera|malnutrition|evacuees|missing\b|genocide|aid\b)\b"),
    ("Negotiations", r"\b(talks|ceasefire|negotiat\w*|envoy|mediat\w*|truce|summit|accord|treaty|peace (?:plan|deal|process)|deal (?:on|with))\b"),
    ("Politics", r"\b(minister\w*|diplomat\w*|embassy|ambassador|UN\b|United Nations|coalition|election\w*|parliament|Knesset|court|ruling|cabinet|government|president|prime minister|crown prince|emir|king|protest\w*|confidence vote|legal status|deport\w*|visa\w*|PM\b|premier|leader\w*|presidents?|presidential|foreign minister|FM\b|handover|takes power|in office|appointment|mayors?|congratulat\w*|Security Council|state (?:probe|inquiry)|ouster|ousts?|unseat\w*|topples?|regime|transition|Hezbollah|lawmakers|Congress|midterms?|delegation|reinstat\w*|administrative detention|rights\b|annex\w*|sovereignty|White House)\b"),
]


# ---------------------------------------------------------------------------------------------------------------
# Relevance gate. A headline is kept only if its TITLE names the region or a global energy driver and it scores
# high enough on topic. Summary datelines ("Dubai:") and a Gulf city name alone are not relevance. worker/src/index.js
# carries the same rules (relevanceKeep); tests/fixtures/news-relevance.json is run against both.
# ---------------------------------------------------------------------------------------------------------------
def _rx(*alternatives):
    return re.compile("|".join(alternatives), re.I)


# Routine lifestyle, events, property, sport, entertainment, weather, retail, tourism, PR and human-interest items.
# Dropped unless EXCEPTION matches the title.
HARD_EXCLUDE = _rx(
    r"firework", r"\bnew year\b", r"\bhatta winter\b", r"\bfestivals?\b", r"\bconcerts?\b", r"\bbrunch", r"\blifestyle\b",
    r"weekend guide", r"things to do", r"where to (?:watch|eat|shop|go)", r"drone shows?", r"light shows?", r"\bparade\b",
    r"march of the union", r"national day celebrat",
    r"property (?:hotspots?|launch\w*|prices?|market|investment)", r"rental (?:market|court|index)", r"most popular areas",
    r"holiday homes", r"\bvillas?\b", r"penthouse", r"\bapartments?\b", r"off-plan", r"\bhomebuyers?\b", r"tenancy",
    r"corporate housing", r"real estate (?:fund|investment fund|launch|project|market|transactions|recovery)",
    r"waterfront", r"mixed-use", r"megaproject", r"\d[\d,]* (?:homes|units)\b", r"\bdevelopments? (?:launch|signs)",
    r"\bstadium", r"football", r"soccer", r"cricket", r"tennis", r"\bgolf\b(?! (?:of|coast))", r"basketball", r"\bFIFA\b",
    r"(?<!Arab )\bleague\b", r"Manchester (?:United|City)", r"Man United", r"Formula 1", r"\bF1\b", r"Grand Prix", r"\bGP\b",
    r"McLaren", r"\bmarathon\b(?! (?:talks|negotiations|session|meeting))", r"olympic", r"\bANOC\b", r"athlet", r"tournament",
    r"championship", r"regatta", r"horse rac",
    r"celebrity", r"(?<!state )\bactors?\b", r"actress", r"singer", r"\bfilm\b", r"movie", r"cinema", r"Bollywood", r"\balbum",
    r"book fair", r"art (?:week|fair)", r"museum", r"Guggenheim", r"culture summit",
    r"\b(?:art|charity|jewel\w*|cars?|vintage|plate)\s+auctions?\b", r"auction house", r"Sotheby", r"Christie's",
    r"weather", r"rain(?:fall)? alert", r"\bfog\b", r"cloud-seeding", r"hottest year", r"horoscope", r"recipes?", r"restaurant",
    r"dining", r"\bchef\b", r"perfume", r"fashion", r"luxury", r"jewel", r"gold (?:prices?|rate)",
    r"shopping", r"smart buys", r"amazon deals", r"\bsale\b(?! of)", r"\bdiscount(?:s|ed)?\b(?! rate)", r"black friday",
    r"\bmalls?\b", r"retail (?:market|demand)", r"premium economy", r"travel alert", r"passengers? expected",
    r"flying (?:from|this)", r"AirTag", r"Apple Pay", r"WhatsApp",
    r"\bschool\b", r"students?\b", r"university", r"teachers?\b", r"\bexams?\b", r"diploma programmes", r"jobs of the future",
    r"cancer", r"patients", r"hospital beds", r"wellness", r"longevity", r"clinic\b", r"robotic surgery", r"trachoma",
    r"tourism (?:campaign|revenue|promotion)", r"tourists?\b", r"\bhotels?\b", r"\bresorts?\b(?! to)", r"staycation", r"days off",
    r"public holidays? (?:for|announced)", r"Isra Wal Miraj",
    r"lottery", r"raffle", r"jackpot", r"Big Ticket", r"award ceremony", r"\bawards? (?:night|gala|winners?)\b", r"\b20\d\d awards\b",
    r"\bwins? .{0,25}(?:prize|award|title)", r"named .{0,30}of the Year", r"influencer", r"wedding", r"crowned",
    r"traffic (?:law|violation|fines)", r"black points", r"speed limit", r"road closures? for", r"parking", r"driving licen[cs]",
    r"autonomous vehicles?", r"seaglider",
    r"\bGTA\b", r"Grand Theft Auto", r"video game", r"esports",
    r"\bGitex\b", r"showcases?", r"unveils .{0,30}(?:platform|assistant|initiatives?)", r"official partner", r"halal certif",
    r"lab-grown", r"robots across",
    r"road crash", r"car plunges", r"bus overturns", r"mauled", r"trampoline", r"stranded hiker",
    r"kills (?:his|her) (?:wife|husband|daughter|son)", r"wife kills", r"mother kills", r"father for refusing",
)
# Accidents and human-interest crime are dropped even though they contain "killed", unless SECURITY also matches: a
# commander's car crash, a military aircraft or a gas leak set off by a strike is a security story.
ARMED = re.compile(
    r"\b(?:air ?strikes?|missiles?|rocket (?:attack|fire|strike)s?|rockets? (?:hit|struck|fired|land\w*|rain\w*|kill\w*)|(?:hit|struck|downed|targeted|attacked|set ablaze) by (?:an? )?(?:\w+ )?"
    r"(?:drones?|missiles?|rockets?|projectiles?|shells?)|drones? (?:hits?|struck|strikes?|attack\w*|target\w*|kill\w*)|car bomb\w*|bombings?|bombed|bombers?|bombs|bomb (?:blast|attack|kills)|shelling|"
    r"shells (?:hit|kill\w*|struck)|gunm[ae]n|gunfire|shot (?:dead|down)|ambush\w*|land ?mines?|assassinat\w*|coup (?:attempt|plot)|deposed|seized by|stormed|overruns?|"
    r"militias? clash|clashes (?:kill|erupt|leave)\w*|armed (?:group|men|clashes)|(?:raid|attack|strike)s? (?:kills?|leaves?|injures?|wounds?))\b", re.I)
SECURITY = re.compile(
    r"\b(?:air ?strikes?|(?:strikes?|struck)(?! (?:gold|a deal|deal))|missiles?|rockets?|drones?(?! shows?)|bomb\w*|shell(?:ing|ed)|gunm[ae]n|gunfire|gunship|shoot\w*|shot dead|"
    r"clash\w*|fighting|land ?mines?|ambush\w*|storm(?:s|ed)|militants?|militias?|fighters?|jihadis?|ISIS|ISIL|Islamic State|soldiers?|troops|army|military|navy|naval|warships?|destroyers?|warplanes?|"
    r"commanders?|assassinat\w*|sabotag\w*|Black Hawk|Apache|helicopters?|chopper|(?:fighter|military) jets?|aircraft|F-\d\d|peacekeepers?|convoy|envoys?|negotiators?|"
    r"scientists?|(?:prime )?ministers?|president|emir|IRGC|Hezbollah|Hamas|Houthis?|Mossad|IDF|CENTCOM|naval mines?|sea mines?)\b", re.I)
ACCIDENT = _rx(
    r"road crash|car crash|car plunges|bus overturns|traffic accident|mauled|trampoline|mispronounced|kills (?:his|her) (?:wife|husband|daughter|son)|wife kills|mother kills|girl killed by father",
    r"\b(?:killed|dies?|died|injured|hurt) in (?:an? )?(?!(?:\w+ ){0,2}(?:plane|jet|air|aircraft|helicopter|drone|military|army|train)\b)(?:\w+ ){1,2}crash\b",
    r"^(?:Dubai|Abu Dhabi|Sharjah|Ajman|Fujairah|Ras Al Khaimah) crash:",
    r"\b(?:attacked|bitten|killed|trampled|stung) by (?:an? |the )?(?:(?:runaway|stray|wild|pet|loose|rabid|escaped) )*(?:horse|camel|bull|dog|shark|bear|lion|tiger|leopard|hyena|snake|crocodile|wol(?:f|ve)|bee)s?\b",
    r"\brunaway (?:horse|camel|bull)\b",
    r"\b(?:father|mother|couple|family|siblings|children)\b.{0,60}\bgas leak\b",
    r"\bwho (?:killed|murdered|stabbed|strangled) (?:his |her |their )?(?:own )?(?:father|mother|wife|husband|son|daughter|brother|sister|parents)\b",
)
# Protocol and PR filler. It costs points unless the title also has a strong security term.
SOFT_FILLER = re.compile(
    r"\b(partners? (?:to|with)|island expansion|arrives? in|departs?|receives? (?:credentials|delegation)|meets? (?:with )?(?:counterpart|delegation|ambassador|former)|participates? in|partnership|MoU|memorandum|forum|business council|chamber|roundtable|conference|summit opens|exhibition|pavilion|launch(?:es|ed)? (?:a |its |new )?(?:platform|app|programme|initiative|service)|appoints?|signs? (?:agreement|deal) to (?:boost|enhance|explore)|explores? (?:ties|cooperation|opportunities))\b",
    re.I)
# A security, sanctions, market-moving, regulatory or safety term in the title lifts a hard exclusion.
# "military" is deliberately absent: "military music" is not security news.
EXCEPTION = re.compile(
    r"\b(new (?:federal )?law|federal law|decree|regulation|illicit|scandal|probe|fraud|corruption|laundering|strikes?|struck|attack\w*|missile\w*|drones? (?:strike|attack|hit)|intercept\w*|killed|explosion\w*|blast|projectile|Houthi\w*|Hezbollah|Hamas|IRGC|protest\w*|riot\w*|security forces|army|troops|militia\w*|blockade|sanction\w*|OFAC|OFSI|designat\w*|seiz\w*|airspace|GPS jamming|evacuat\w*|curfew|war|ceasefire|central bank|rate (?:hike|cut)s?|OPEC\+?|Brent|oil prices?|capital controls|default|downgrad\w*|sovereign|boycott\w*|geopolit\w*|diplomat\w*)\b",
    re.I)
# Region anchors (title only). Countries, institutions and actors count fully; a city counts at a penalty.
STATE_ANCHOR = re.compile(
    r"\b(UNRWA|UNIFIL|Iran\w*|Tehran|Hormuz|Houthi\w*|Yemen\w*|Red Sea|Bab el-Mandeb|Bab al-Mandab|Saudi\w*|UAE|Emirat\w*|Qatar\w*|Kuwait\w*|Oman\w*|Bahrain\w*|GCC|Gulf (?:states|countries|markets|stocks|bourses|banks|economies|Arab|allies|airlines|shipping|oil|exports|of Oman|of Aden)|Arabian Gulf|Persian Gulf|Egypt\w*|Suez|Israel\w*|Gaza|West Bank|Palestin\w*|Leban\w*|Hezbollah|Syria\w*|Iraq\w*|Kurd\w*|Turkey|Turkish|T[uü]rkiye|Libya\w*|Sudan\w*|Jordan\w*|Morocc\w*|Algeri\w*|Tunisi\w*|Somali\w*|Ethiopia\w*|Eritrea\w*|Djibouti|Middle East|Mideast|MENA|Arab League|OPEC|Aramco|ADNOC|QatarEnergy|PIF|Mubadala|ADIA|ADQ|QIA|ADGM|DIFC|DFSA|FSRA|CBUAE|SAMA|Hamas|IRGC|CENTCOM|UKMTO|Netanyahu|Eisenkot|Erdo[gğ]an|Araghchi|Khamenei|Pezeshkian|Sharaa|Aoun|Sisi|Haftar|Fujairah|Ras Laffan|Musandam|Jebel Ali)\b",
    re.I)
# A city, base or oil port, or a person who stands for a state. On its own it is not relevance, but an armed event there is.
CITY_ANCHOR = re.compile(
    r"\b(Dubai|Abu Dhabi|Sharjah|Ajman|Ras Al Khaimah|Doha|Riyadh|Jeddah|Muscat|Manama|Cairo|Beirut|Baghdad|Damascus|Amman|Ankara|Istanbul|Tripoli|Khartoum|Sanaa|Aden|Taiz|Marib|Hod[ei]+dah?|Ja?izan|Jazan|Mukalla|Socotra|Hadh?ramaw?t|Erbil|Basrah?|Mosul|Kirkuk|Sulaymaniyah?|Halabja|Khor Mor|Isfahan|Natanz|Fordow|Bushehr|Kharg|Zahedan|Tabriz|Bandar Abbas|Aleppo|Homs|Tartus|Latakia|Idlib|Daraa|Suwa[iy]da|Sweida|Deir ez-Zor|SDF|Jerusalem|Tel Aviv|Haifa|Eilat|Dimona|Jenin|Nablus|Hebron|Ramallah|Rafah|Khan Younis|IDF|King Abdullah|RSF|Darfur|Kordofan|El[- ]Fasher|El[- ]Obeid|Omdurman|Fidan|Benghazi|Misrata|Tobruk|Sirte|Derna|Sinai|Tigray|Al[- ]Shabaab|Mogadishu|Ras Tanura|Abqaiq|Dhahran|NEOM|Yanbu|Al[- ]Udeid|Mina Al[- ]Ahmadi|Mohammed bin Salman|MBS|Sultan Haitham)\b",
    re.I)
# A story on the oil or shipping market that names the Gulf or the Middle East belongs with the Gulf's energy news.
MIDEAST_ENERGY = re.compile(r"^(?=.*\b(?:Middle East|Mideast|Gulf)\b)(?=.*\b(?:oil|crude|LNG|shipping|freight|econom\w*)\b)", re.I)
GULF_CITY = re.compile(r"\b(?:Dubai|Abu Dhabi|Sharjah|Ajman|Ras Al Khaimah|Jeddah)\b", re.I)
# "pro-Israel lawmaker" and "anti-Israel protest" describe a side, often in another country's politics. They do not
# place a story in the region, so they are taken out before the region anchors are read.
SIDE_WORD = re.compile(
    r"\b(?:pro|anti)-(?:Israel\w*|Palestin\w*)(?= (?:\w+ )?(?:law ?makers?|politicians?|senators?|congress\w*|candidates?|lobby\w*|donors?|"
    r"PACs?|Democrats?|Republicans?|MPs?|mayors?|students?|campus\w*|activists?|influencers?|rall(?:y|ies)|march(?:es)?|demonstrat\w+|"
    r"protests?|chants?|slogans?|posts?|posters?|content|stances?|views?|bias|part(?:y|ies)|vot\w+|billionaires?|editors?|ads?)\b)", re.I)
# Another country's case about people from the region, such as a US court on Somali refugees. It stays on the wire but
# says nothing about risk in the theatre.
DIASPORA = re.compile(
    r"\b(?:Somali|Syrian|Iranian|Yemeni|Sudanese|Iraqi|Lebanese|Palestinian|Libyan|Egyptian|Turkish|Ethiopian|Eritrean)s? "
    r"(?:refugees?|immigrants?|migrants?|asylum[- ]seekers?|nationals?|students?|deportation)\b"
    r"|\b(?:Somalis|Syrians|Iranians|Yemenis|Iraqis|Palestinians|Libyans|Egyptians|Sudanese|Lebanese)\b", re.I)
HOST_COUNTRY = re.compile(
    r"\b(?:US|U\.S\.|Washington|Trump\w*|Rubio|ICE|federal judges?|Minnesota|UK|Britain|British|Home Office|German\w*|Swed\w*|Danish|Denmark|"
    r"Austria\w*|Dutch|Netherlands|France|French|Canad\w*|Australia\w*)\b")
PROTECTED_STATUS = re.compile(r"\btemporary protected status\b", re.I)
EXPULSION = re.compile(r"\b(?:deport\w*|leave (?:the )?US|protected status|residency|expel\w*|expulsions?|resettl\w*|remov(?:e|es|al)|green cards?|lawsuits?|judges?|courts?)\b", re.I)
# On the wire but no measure of risk: awards and rankings, culture, sport, conference billing, hotel openings, ordinary
# crime. An attack, protest or sanction in the same headline overrides it.
OFF_TOPIC = _rx(
    r"\bWorld Cup (?:berth|qualif\w*|place|spot|squad|draw)\b", r"\b(?:FA|football) chief\b",
    r"\b(?:30 under 30|40 under 40)\b", r"\bbest cit(?:y|ies)\b", r"\b(?:maturity|open data|happiness|quality of life) index\b",
    r"\branks? (?:first|second|third|\w+th) (?:globally|worldwide|in the world)\b", r"\brise in (?:the )?global rankings\b",
    r"\bin just \w+ minutes\b", r"\bpurple gold\b", r"\bcommemorative\b", r"\bresidency through investment\b",
    r"\bas speaker at\b", r"\bto take cent(?:er|re) stage at\b", r"\byears (?:of broadcasting|on air)\b",
    r"\bRadio Dabanga(?:['’]s role| brings| marks)\b", r"^Dabanga \d+:", r"\bbrings? \w+['’]s legacy to\b",
    r"\bopera\b", r"\bkeffiyeh\b", r"\bTV (?:series|producer|drama)\b", r"\bhandi?crafts?\b", r"\bAramaic\b", r"\bYalda\b", r"\bfeast of\b",
    r"\bUNESCO (?:World )?Heritage\b", r"\bnature reserves?\b", r"\bluxury\b",
    r"\bwanted (?:by Interpol|suspects and violators|for sexual)\b", r"\bsexual assaults? on minors\b", r"\bholiday destination\b", r"\bDestination Red Sea\b")
# A toll of road deaths, however high, is not a security event.
ROAD_TOLL = re.compile(r"\broad (?:accidents?|deaths?|crashes)\b", re.I)
GLOBAL_ENERGY = re.compile(
    r"\b(oil (?:prices?|market|demand|supply|rises|falls|climbs|slips|dips|fluctuates|trades|little changed)|crude (?:prices?|oil|imports|buying|stocks|forecast)|Brent|OPEC\+?|global oil|oil surplus|tanker (?:rates|attacks|market)|shadow fleet|LNG (?:supply|market|prices?)|freedom of navigation)\b",
    re.I)
STRONG = re.compile(
    r"\b(war\b|wars\b|fighting|bomb\w*|ships? catch\w* fire|strikes?|struck|attack\w*|missile\w*|drones? (?:strike|attack|hit|struck)|intercept\w*|killed|kills|dead|casualt\w*|explosion\w*|blast|projectile|mine[sd]?\b|raid\w*|clash\w*|troops|military|navy|naval|airstrike\w*|shelling|ceasefire|truce|hostage\w*|nuclear|enrichment|IRGC|Hezbollah|Hamas|Houthi\w*|RSF|IDF|militia\w*|insurg\w*|coup|protest\w*|unrest|riot\w*|arrest\w*|detain\w*|kidnap\w*|spy\w*|espionage|cyber\w*|terror\w*|smuggl\w*|famine|starvation|displace\w*|humanitarian|aid (?:to|access|convoy)|blockade|sanction\w*|OFAC|OFSI|designat\w*|embargo|export controls?|asset freez\w*|sanctions?-bust\w*|evasion|seiz\w*|Hormuz|Red Sea|Bab el-Mandeb|Suez|UKMTO|tanker\w*|shipping|vessel\w*|maritime|freight|airspace|GPS jamming|evacuat\w*)\b",
    re.I)
MEDIUM = re.compile(
    r"\b(stocks?|shares|trading|price hike|LNG|production|T-bills?|treasury bills?|(?:debt|bond|sukuk|bill) auctions?|bond sale|sukuk|air defen[cs]es?|S-400|F-35|weapons|arms|aid\b|water security|bankruptcy|restructuring|oil|crude|Brent|OPEC\+?|natural gas|gas (?:fields?|output|exports?|imports?|shortage|supply|transit|flows?)|refiner\w*|fuel (?:prices?|shortage|subsid\w*)|pipeline|barrels?|bpd|petrochem\w*|central bank|interest rates?|rate (?:hike|cut)s?|base rate|basis points|bps\b|inflation|GDP|budget|fiscal|deficit|debt|Eurobond|IMF|World Bank|credit rating|downgrad\w*|upgrad\w*|Moody|Fitch|currency|devaluat\w*|reserves|sovereign|wealth fund|PIF|Mubadala|ADIA|ADQ|QIA|stock market|bourse|Tadawul|EGX|IPO|index|capital (?:flows?|controls?|markets?)|foreign (?:direct )?investment|FDI|foreign ownership|trade (?:deal|agreement|war|routes?|exchanges?)|tariff\w*|export\w*|subsid\w*|economy|economic|recession|federal law|new law|decree|regulat\w*|rules? for|licen[cs]\w* regime|free zones?|short selling|ETFs?|crypto|Bitcoin|digital assets?|DFSA|FSRA|SCA\b|CBUAE|SAMA|minister\w*|foreign minister|prime minister|president|crown prince|emir|king|cabinet|parliament|Knesset|election\w*|coalition|government|talks|negotiat\w*|envoy|mediat\w*|diplomat\w*|summit|Security Council|UN\b|United Nations|Arab League|condemn\w*|accord|treaty|pact|defen[cs]e|security|airline\w*|aviation|flights?)\b",
    re.I)
CONFLICT_ACTOR = re.compile(
    r"\b(Iran\w*|Tehran|Israel\w*|Gaza|West Bank|Palestin\w*|Syria\w*|Iraq\w*|Leban\w*|Hezbollah|Yemen\w*|Houthi\w*|Sudan\w*|Libya\w*|Somali\w*|Hamas|IRGC|Kurd\w*|Hormuz|Red Sea|UNRWA|UNIFIL|Netanyahu|Eisenkot|Araghchi|Khamenei|Pezeshkian|Sharaa)\b",
    re.I)
# Local stories that matter to a Dubai-based finance and compliance reader: regulation, markets, tax, the central
# bank, aviation and airspace disruption, security and residents' safety. +2 when a Gulf state or city is named.
LOCAL_MARKET = re.compile(
    r"\b(ADX|DFM|Tadawul|QSE|Boursa|EGX|Abu Dhabi Securities Exchange|Dubai Financial Market|stock (?:market|exchange)|exchange|IPO\w*|listings?|ETFs?|24-hour trading|foreign investors?|investment inflows|borrowing costs|interest rates?|VAT|corporate tax|income tax|excise|customs|Jebel Ali|Khalifa Port|Cepas?|trade agreements?|new law|federal law|decree|regulat\w*|rules for|licen[cs]\w*|bankruptcy|DFSA|FSRA|SCA\b|CBUAE|central bank|airspace|flights? (?:resume|suspend\w*|cancel\w*|divert\w*)|resumes? .{0,30}flights|GPS jamming|civil defence|residents need to know)\b",
    re.I)
TIER1_GLOBAL = {"Bloomberg", "Financial Times", "Reuters", "The Wall Street Journal", "AP News", "BBC News"}
TRANSMISSION = re.compile(
    r"\b(rate (?:hike|cut)s?|interest rates?|central bank|ECB|Fed\b|inflation|bond yields?|oil|crude|LNG|gas prices?|freight|shipping|tankers?|sanctions?|insurance premiums?|war-risk)\b",
    re.I)
# Section-level noise on a publisher's own URL (Gulf News, Khaleej Times and others). Overridden by EXCEPTION.
PATH_DENY = re.compile(
    r"/(?:sport|sports|entertainment|celebrity|lifestyle|life-and-living|living-in-uae|best-buys|gn-focus|ask-gulf-news|your-money|kt-smart-buys|business/property|business/corporate-news|business/company-releases|business/retail|uae/education|uae/health|world/asia|world/court-crime|offbeat|horoscope|food|travel|property)(?:/|$)",
    re.I)
AHRAM_SUFFIX = re.compile(r"\s+-\s+[^-]{2,40}\s+-\s+(?:Egypt|World|Business|Region|Foreign Affairs|Al-Ahram Weekly)\s*$")


def _title_score(title, summary=""):
    s = 0
    if STRONG.search(title) or ARMED.search(title):
        s += 3
    if MEDIUM.search(title):
        s += 2
    if CONFLICT_ACTOR.search(title):
        s += 3
    elif STATE_ANCHOR.search(title):
        s += 1
    if summary and (STRONG.search(summary) or MEDIUM.search(summary)):
        s += 1
    if SOFT_FILLER.search(title) and not STRONG.search(title):
        s -= 3
    return s


def _path_denied(url):
    if not url or "news.google.com" in url:
        return False
    try:
        return bool(PATH_DENY.search(urlsplit(url).path))
    except (TypeError, ValueError):
        return False


def relevance_decision(title, source="", url="", summary="", label=""):
    """Return (keep, reason). Rules, in order: generic recap, accident, hard exclusion, URL-path deny, title anchor,
    then a topic score against the source's threshold (3, or 4 for STRICTEST outlets)."""
    base = norm_src((source or "").replace(" (via Google News)", ""))
    t = AHRAM_SUFFIX.sub("", title or "").strip()
    if sports_feature(t):
        return False, "sports"
    if GENERIC_HEADLINE.fullmatch(t):
        return False, "generic"
    if ACCIDENT.search(t) and not SECURITY.search(t):
        return False, "accident"
    t = SIDE_WORD.sub("", t)
    exc = bool(EXCEPTION.search(t) or ARMED.search(t))
    if HARD_EXCLUDE.search(t) and not exc:
        return False, "hard_exclude"
    if _path_denied(url) and not exc:
        return False, "path_deny"
    state, city, glob = bool(STATE_ANCHOR.search(t)), bool(CITY_ANCHOR.search(t)), bool(GLOBAL_ENERGY.search(t))
    if not (state or city or glob):
        # Market transmission: a tier-1 global outlet's macro, energy or shipping headline whose summary ties it to a theatre.
        if base in TIER1_GLOBAL and TRANSMISSION.search(t) and summary and CONFLICT_ACTOR.search(summary):
            return True, "transmission"
        return False, "no_title_anchor"
    sc = _title_score(t, summary)
    if glob and not state:
        sc += 1
    if city and not state and not glob:
        sc += 1 if ARMED.search(t) else -2  # a city name alone is not relevance, but an armed event there is
    if LOCAL_MARKET.search(t) and (state or city):
        sc += 2
    threshold = 4 if base in STRICTEST else 3
    if sc >= threshold:
        return True, f"score={sc}/thr={threshold}"
    # Structural economic changes and infrastructure procurement decisions stay when a region or energy anchor is present.
    if (state or glob) and (STRATEGIC_ECONOMICS.search(t) or infrastructure_decision(t)):
        return True, "structural"
    return False, f"score={sc}/thr={threshold}"


def relevance_keep(title, source="", url="", summary="", label=""):
    return relevance_decision(title, source, url, summary, label)[0]


UKMTO_NOTICE = re.compile(r"UKMTO #?([\d-]+) · ")
MARITIME_OFFICE = re.compile(r"\b(?:UKMTO|JMIC)\b", re.I)
# A ship attacked off a Gulf state is in the shipping lanes, not on that state's territory.
SHIP_HIT_AT_SEA = re.compile(
    r"^(?!.*\b(?:terminal|refinery|port|depot|airport|base|facility|plant)s? (?:(?:was|is|were) )?(?:hit|struck|attacked|targeted|bombed)\b)"
    r"(?=.*\b(?:tankers?|ships?|vessels?|carriers?)\b)(?=.*\b(?:hits?|struck|attack\w*|projectiles?|ablaze|incident)\b)"
    r"(?=.*\b(?:off(?: the coast of)?|north of|south of|east of|west of) (?!the hook\b|guard\b|limits\b|to\b|after\b|on\b)[a-z])", re.I)


def classify_theatre(title, desc):
    """Theatre from the headline first. The summary is consulted only when the headline names no theatre but
    does carry a region anchor or a market-transmission term, so a passing mention in a summary cannot move an
    unrelated story. With no match the fallback is the Gulf theatre (the front end has no generic theatre)."""
    title = SIDE_WORD.sub("", title)
    best = classify_scored(title, "", THEATRES, "") or classify_scored(title, "", THEATRE_FALLBACK, "")
    if not best and (STATE_ANCHOR.search(title) or CITY_ANCHOR.search(title) or TRANSMISSION.search(title)):
        best = classify_scored("", desc, THEATRES, "")
    if UKMTO_NOTICE.match(title):   # filed by its place alone; the Gulf and the Gulf of Oman belong to the Hormuz file
        return best if best in ("redsea", "nile") else "hormuz"
    if best == "gulf" and (SHIP_HIT_AT_SEA.search(title) or MARITIME_OFFICE.search(title)):
        return "hormuz"
    if best:
        return best
    # A shipping notice that names no other area is about the approaches these offices watch.
    return "hormuz" if MARITIME_OFFICE.search(title) else "gulf"


def theatre_matched(title, desc=""):
    """True when a theatre rule matched the headline (or, as classify_theatre allows, the summary). False means the
    theatre is the Gulf fallback and must not count as Gulf exposure."""
    title = SIDE_WORD.sub("", title)
    if any(re.search(rx, title, re.I) for _, rx in [*THEATRES, *THEATRE_FALLBACK]) or MARITIME_OFFICE.search(title):
        return True
    return bool(classify_scored("", desc, THEATRES, "")) and bool(
        STATE_ANCHOR.search(title) or CITY_ANCHOR.search(title) or TRANSMISSION.search(title))


def foreign_case(title):
    """Another country's court or immigration case about people from the region, with no place in the region named."""
    if HOST_COUNTRY.search(title) and PROTECTED_STATUS.search(title):
        return True
    if not (DIASPORA.search(title) and HOST_COUNTRY.search(title) and EXPULSION.search(title)) or EXCEPTION.search(title):
        return False
    rest = DIASPORA.sub("", title)
    return not (STATE_ANCHOR.search(rest) or CITY_ANCHOR.search(rest))


GRAVE = re.compile(r"\b(?:kill\w*|massacre\w*|war|coup|famine|explosions?|blasts?|attack\w*|struck|strikes?)\b", re.I)


def off_theatre(title, desc=""):
    """True when a story says nothing about risk in the theatre it is filed under: the headline names nowhere in the
    region (the Gulf fallback), or it is an accident, ordinary crime, another country's case about people from the region
    or a subject in OFF_TOPIC. An armed event is never off. The story stays on the wire, but Theatre intelligence does
    not list it and no level is rated on it. worker/src/index.js carries the same rule (offTheatre)."""
    title = (title or "")[:300]
    if not (theatre_matched(title, desc) or STATE_ANCHOR.search(SIDE_WORD.sub("", title)) or GULF_CITY.search(title)
            or MIDEAST_ENERGY.search(title)):
        return True
    if foreign_case(title) and not ARMED.search(title):
        return True
    if SECURITY.search(title) or ATTACK_CONTEXT.search(ACCIDENT.sub("", title)):
        return False
    if ACCIDENT.search(title) or ROAD_TOLL.search(title) or road_incident(title) or civil_disaster(title):
        return True
    return bool(OFF_TOPIC.search(title)) and not (EXCEPTION.search(title) or GRAVE.search(title))


def fetch(url, timeout=25):
    """Download a feed or page: public http(s) hosts only (also across redirects), size capped before and after decompression."""
    return fetch_bytes(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip, deflate",
                                     "Accept-Language": "en-US,en;q=0.9"}, timeout=timeout)


def tag(e):
    return e.split("}", 1)[-1]


def plain(raw):
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", raw or "", flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(text)).split())


def feed_snippet(title, *fields):
    """World Monitor digest contract, kept separate from the evidence path."""
    best = max(map(plain, fields), key=len, default="")
    if len(best) < 40 or best.casefold() == plain(title).casefold():
        return ""
    return best[:400]


def parse(data):
    head = data[:4096].lower() if isinstance(data, (bytes, bytearray)) else str(data)[:4096].lower().encode()
    if b"<!doctype" in head or b"<!entity" in head:
        raise ValueError("DTD and entity declarations are not accepted in feeds")
    root = ET.fromstring(data)
    if root.tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset":
        ns = {"map": "http://www.sitemaps.org/schemas/sitemap/0.9",
              "n": "http://www.google.com/schemas/sitemap-news/0.9"}
        rows = []
        for page in root.findall("map:url", ns):
            article = page.find("n:news", ns)
            if article is None:
                continue
            link = page.findtext("map:loc", "", ns).strip()
            title = article.findtext("n:title", "", ns).strip()
            date = article.findtext("n:publication_date", "", ns).strip()
            language = article.findtext("n:publication/n:language", "", ns).lower().strip()
            if language and language.split("-")[0] != "en":
                continue
            if link.startswith("https://") and title and date and "/opinion/" not in link:
                rows.append({"link": link, "title": title, "date": date})
        return rows
    if tag(root.tag).lower() not in {"rss", "feed", "rdf"}:
        raise ValueError("Not an RSS or Atom feed")
    out = []
    for it in root.iter():
        t = tag(it.tag)
        if t not in ("item", "entry"):
            continue
        d = {}
        for c in it:
            ct = tag(c.tag)
            if ct == "title":
                d["title"] = "".join(c.itertext()).strip()
            elif ct == "link" and c.get("rel", "alternate") == "alternate":
                link = (c.text or "").strip() or c.get("href", "")
                if link:
                    d.setdefault("link", link)
            elif ct in ("pubDate", "published", "date", "Date.Issued", "updated"):
                timestamp = (c.text or "").strip()
                if timestamp:
                    d[ct] = timestamp
            elif ct in ("description", "summary"):
                val = "".join(c.itertext()).strip()
                if val:
                    d.setdefault("desc", val)
            elif ct == "encoded" or c.tag in ("{http://www.w3.org/2005/Atom}content", "content"):
                val = "".join(c.itertext()).strip()
                if val:
                    d.setdefault("content", val)
            elif ct == "source":
                d["src"] = (c.text or "").strip()
                if c.get("url"):
                    d["srcUrl"] = c.get("url").strip()
        has_publisher_title = bool(d.get("title"))
        if not has_publisher_title and d.get("desc"):
            lines = [plain(ln) for ln in re.split(r"[\r\n]+", d["desc"]) if plain(ln)]
            if lines:
                title = lines[0]
                if len(title) < 90 and len(lines) > 1:
                    joined = " · ".join(lines)
                    title = joined if len(joined) <= 220 else joined[:219].rsplit(" ", 1)[0].rstrip(" ·,;") + "…"
                elif len(title) > 220:
                    title = title[:219].rsplit(" ", 1)[0].rstrip(" ·,;") + "…"
                d["title"] = title
        d["snippet"] = feed_snippet(d.get("title"), d.get("desc") if has_publisher_title else "", d.get("content"))
        if not d.get("desc") and d.get("content"):
            d["desc"] = d["content"]
            d["contentOnly"] = True
        # In Atom feeds a revision is often listed first. Keep the publisher's
        # original time whenever it exists so editing does not make an old story new.
        d["date"] = next((d[key] for key in ("published", "pubDate", "date", "Date.Issued", "updated") if d.get(key)), "")
        out.append(d)
    return out


def to_utc(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        try:
            d = parsedate_to_datetime(s)
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def clean(s, n, ellipsis=False):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= n:
        return s
    if not ellipsis:
        return s[:n]
    cut = s[: n - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") + "…"


# Publisher promos inside RSS descriptions, for example Al Arabiya's "follow our Google News channel" line.
FEED_BOILERPLATE = re.compile(r"For (?:all )?the latest (?:headlines|updates)[^.]{0,80}?(?:follow our|visit our)[^.]{0,80}\.", re.I)


# Strip bracketed promotions before truncation, including on retained feed rows.
LIVE_BLOG_PROMO = re.compile(
    r"^\[?\s*(?:editor['’]s note:\s*)?follow\b[^\].!?]{0,90}\blive[ -]?blog\b[^\]]{0,180}\]\s*", re.I)

# Publisher furniture that is not a summary: video timestamps, newsletter blurbs, sign-up prompts.
JUNK_SUMMARY = re.compile(
    r"^source:\s.{0,60}\b\d{1,2}:\d{2}\s*$|\bnewsletter\b|^also in today|\bsign up\b|\bget caught up\b|\bsubscribe\b|"
    r"\bclick here\b|^read more\b|^(?:watch|listen)\b|\ball rights reserved\b|^\W*$", re.I)


def usable_summary(text, title=""):
    """Return the summary only when it adds something: not junk, at least six words, and not just the headline again."""
    s = LIVE_BLOG_PROMO.sub("", (text or "").strip())
    if not s or JUNK_SUMMARY.search(s) or len(s.split()) < 6 or not summary_matches(title or "", s):
        return ""
    words, head = title_tokens(s), title_tokens(title or "")
    if words and head and len(words - head) < 3:
        return ""
    return s


def summary_candidate(raw, title, n=300):
    s = clean(raw, 1200)
    if not s:
        return ""
    if title and s.lower().startswith(title.lower()):
        s = s[len(title) :].lstrip(" :-–—")
    s = re.sub(
        r"^Submitted by [^0-9]+ on (?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s*\d{2}/\d{2}/\d{4}\s*-\s*\d{2}:\d{2}\s*",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+[A-Z][a-z]+\s+\d{1,2},\s+\d{4}\s*",
        "",
        s,
    )
    if title and s.lower().startswith(title.lower()):
        s = s[len(title) :].lstrip(" :-–—")
    s = LIVE_BLOG_PROMO.sub("", FEED_BOILERPLATE.sub(" ", s).strip())
    return clean(s, n, ellipsis=True)


def clean_summary(raw, title, n=300):
    return usable_summary(summary_candidate(raw, title, n), title)


def summary_fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest() if text else None


LIVE_COVERAGE_PATH = re.compile(r"/live(?:/|$)|(?:^|[/_-])live[-_]?(?:blogs?|updates?)(?=[/_-]|$)", re.I)


def report_summary(raw, title, url):
    # A rolling page can publish an entry's headline with the entire blog's description.
    try:
        if LIVE_COVERAGE_PATH.search(urlsplit(url).path):
            return ""
    except ValueError:
        return ""
    return clean_summary(raw, title)


def norm_src(src):
    s = re.sub(r"\s*\(\.(?:gov|mil)\)$", "", (src or "").strip())
    return SRC_ALIAS.get(s, s)


def classify_scored(title, desc, rules, default):
    """Score rules with 3x weight on headline matches and 1x on description matches."""
    best, best_score = default, 0
    for name, rx in rules:
        score = 3 * len(re.findall(rx, title, re.I)) + len(re.findall(rx, desc, re.I))
        if score > best_score:
            best, best_score = name, score
    return best


def feed_key(f):
    return hashlib.sha1(f[1].encode()).hexdigest()[:12]


RECOVERY_FEEDS = {feed_key(f): f for f in FEEDS if f[1] in recovery.ROUTES or f[1] in GN_FALLBACK}


def due(f, health, now):
    """A feed that keeps failing is rested with exponential backoff (15 min, 30, 60 ... up to 6 h),
    so one dead source cannot slow every run. It is retried automatically when its rest ends."""
    h = health.get(feed_key(f)) or {}
    nxt = to_utc(h.get("next"))
    return not nxt or nxt <= now


def note_health(f, health, now, ok, error=""):
    k = feed_key(f)
    h = health.get(k) or {}
    h["name"] = recovery.trigger_name(f) if f[0] != "GN" else "Google News: " + re.sub(r"%[0-9A-F]{2}|\+", " ", f[1].split("q=", 1)[-1])[:70].strip()
    if ok:
        h.update({"fails": 0, "lastOk": iso(now), "next": None, "error": ""})
    else:
        fails = int(h.get("fails") or 0) + 1
        cap = 720 if (fails >= 5 and f[0] in FALLBACK_HOSTS) else 360
        rest = 0 if fails < 2 else min(15 * 2 ** (fails - 2), cap)
        h.update({"fails": fails, "error": error[:120], "next": iso(now + timedelta(minutes=rest)) if rest else None})
    health[k] = h


UKMTO_FEED = "https://sccd.royalnavy.mod.uk/api/ukmto/all"
UKMTO_URL = "https://www.ukmto.org/recent-incidents"


def _parse_ukmto(body):
    """Parse UKMTO JSON incident notices into standard feed entry dicts."""
    documents = json.loads(body)
    if not isinstance(documents, list):
        raise ValueError("Not a UKMTO incident list")
    out = []
    for record in documents:
        if not isinstance(record, dict) or record.get("incidentIssuer") != "UKMTO":
            continue
        number = record.get("incidentNumber")
        key = str(record.get("sitecoreId") or "").strip()
        created = str(record.get("utcDateCreated") or "").strip()
        place = clean(record.get("place"), 85)
        kind = clean(record.get("incidentTypeName"), 55)
        if not (number and key and created and place and kind):
            continue
        details = clean(record.get("otherDetails"), 300)
        warning = re.search(r"UKMTO WARNING (\d{1,3}-\d{2})", details, re.I)
        shown = f" #{number}" if isinstance(number, int) and 0 < number < 1000 else (f" {warning[1]}" if warning else "")
        title = f"UKMTO{shown} · {kind} · {place}"
        link = f"{UKMTO_URL}?incident={key}"
        out.append({"title": title, "link": link, "date": created, "desc": details, "snippet": details})
    return out


# The English Asharq feed sometimes ends with this empty analytics tag
# outside the XML document. Accept only the observed shape in a small tail.
ASHARQ_BEACON = re.compile(
    rb'''[ \r\n]{0,8}<script type="module" src="https://static\.cloudflareinsights\.com/beacon\.min\.js/v[a-f0-9]{45}" '''
    rb'''integrity="sha512-[A-Za-z0-9+/]{86}==" data-cf-beacon='\{"version":"\d{4}\.\d{1,2}\.\d{1,2}",'''
    rb'''"token":"[a-f0-9]{32}","spa":2\}' crossorigin="anonymous"></script>[ \r\n]{0,8}'''
)


def verified_publisher_url(publisher, url):
    """Match the configured HTTPS publisher, including its www spelling only."""
    host = DIRECT_HOSTS.get(publisher)
    if not host or not isinstance(url, str) or re.search(r"[\x00-\x20\\\x7f]", url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc.lower() in {
        host, "www." + host, host + ":443", "www." + host + ":443"}


class PublisherGuard(urllib.request.BaseHandler):
    """Check the initial request and every redirect before opening a connection."""
    def __init__(self, feed):
        self.publisher, self.url = feed[:2]

    def https_request(self, request):
        if self.url in recovery.ROUTES:
            if request.full_url != self.url:
                raise UnsafeURL("Unexpected recovery feed redirect")
        elif not verified_publisher_url(self.publisher, request.full_url):
            raise UnsafeURL("Unexpected publisher URL")
        return request

    http_request = https_request


def get(f, cache=None, *, retry_truncated=True):
    """Use a short-lived publisher validator. On 304 merge() rechecks the retained rows."""
    cache = cache if cache is not None else {}
    headers = {"User-Agent": UA, "Accept-Encoding": "gzip, deflate", "Accept-Language": "en-US,en;q=0.9"}
    if not retry_truncated:
        headers.update({"Accept-Encoding": "identity", "Cache-Control": "no-cache"})
    for header in ("ETag", "Last-Modified"):
        value = cache.get(header)
        if value and re.fullmatch(r"[ -~]{1,160}", value):
            headers["If-None-Match" if header == "ETag" else "If-Modified-Since"] = value
    try:
        try:
            request = urllib.request.Request(f[1], headers=headers)
            if f[0] in DIRECT_HOSTS or f[1] in recovery.ROUTES:
                opener = build_opener()
                opener.add_handler(PublisherGuard(f))
                response = opener.open(request, timeout=15)
            else:
                response = open_url(request, timeout=15)
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 304 and ("If-None-Match" in headers or "If-Modified-Since" in headers):
                cache["unchanged"] = True
                return f, [], ""
            raise
        with response:
            body = bounded_decompress(read_capped(response, MAX_BODY_BYTES),
                                      response.headers.get("Content-Encoding", "").lower())
            if f[1] == UKMTO_FEED:
                entries = _parse_ukmto(body)
            else:
                if f[:2] == ("Asharq Al-Awsat", "https://english.aawsat.com/feed") and response.geturl() == f[1]:
                    end = body.rfind(b"</rss>", -512)
                    if end >= 0 and ASHARQ_BEACON.fullmatch(body, end + 6):
                        body = body[:end + 6]
                entries = parse(body)
            cache.clear()
            if entries and f[0] != "GN" and response.geturl() == f[1]:
                for header in ("ETag", "Last-Modified"):
                    value = response.headers.get(header, "")
                    if re.fullmatch(r"[ -~]{1,160}", value):
                        cache[header] = value
        return f, entries, ""
    except Exception as e:
        cache.clear()
        # The Khaleej Times section feeds intermittently stop inside an
        # article. Request one complete copy without validators or compression.
        # Never try to fill in missing XML or accept a partial article.
        if (retry_truncated and f[0] == "Khaleej Times" and isinstance(e, ET.ParseError)
                and str(e).startswith(("unclosed CDATA section", "unclosed token", "no element found"))):
            return get(f, cache, retry_truncated=False)
        print("feed failed:", f[0], f[1][:60], repr(e)[:80], file=sys.stderr)
        return f, None, repr(e)


def gn_label(src_base):
    return ("official" if src_base in OFFICIAL else "state" if src_base in STATE
            else "partisan" if src_base in PARTISAN else "aggregator")


UNUSABLE_FEED_STATUSES = {"empty", "all-undated", "expired", "invalid-links"}


def direct_healthy(name, health):
    """True when every direct feed of this outlet worked on its last attempt."""
    rows = [health.get(feed_key(f)) or {} for f in FEEDS if f[0] == name and f[1] not in recovery.ROUTES]
    return bool(rows) and all(h.get("lastOk") and not h.get("fails")
                              and h.get("status") not in UNUSABLE_FEED_STATUSES for h in rows)


def wanted(f, health, now):
    """A Google News fallback is skipped while the outlet's own feed is healthy."""
    stands_in_for = GN_FALLBACK.get(f[1])
    return due(f, health, now) and not (stands_in_for and direct_healthy(stands_in_for, health))


# Think-tank reports are indexed page by page ("A new security strategy for the Gulf | Conclusion").
REPORT_SECTION = re.compile(r"\s+\|\s+(?:summary|executive summary|introduction|conclusions?|recommendations|acknowledge?ments|"
                            r"about the authors?|endnotes|notes|references|bibliography|annex\w*|appendix\w*|foreword|methodology)\s*$", re.I)


def prefer_direct(items, direct_ok):
    """A working section feed does not imply complete publisher coverage."""
    gn = " (via Google News)"
    originals = {(x["source"], x["title"].casefold()): x for x in items if x["source"] in direct_ok}
    for mirror in items:
        if not mirror["source"].endswith(gn):
            continue
        direct = originals.get((mirror["source"][:-len(gn)], mirror["title"].casefold()))
        seen = mirror.get("storyFirstSeenAt") or mirror.get("firstSeenAt")
        if direct and seen:
            direct["storyFirstSeenAt"] = min(seen, direct.get("storyFirstSeenAt") or seen)
    return [x for x in items if not (x["source"].endswith(gn) and
            (x["source"][:-len(gn)], x["title"].casefold()) in originals)]


def collapse_report_sections(items):
    """Keep one entry per report when an outlet's report arrives as several section pages."""
    kept, seen = [], set()
    for x in items:
        title = x.get("title") or ""
        base = REPORT_SECTION.sub("", title)
        if base == title:
            kept.append(x)
            continue
        key = (norm_src(x.get("source", "").replace(" (via Google News)", "")), title_key(base) or base)
        if key not in seen:
            seen.add(key)
            kept.append({**x, "title": base})
    return kept


def publisher_entry(source, entry):
    # Jordan News stamps Amman local time (UTC+3) with "GMT"; correct offset so fresh posts are not rejected as future.
    if source == "Jordan News" and isinstance(entry.get("date"), str) and entry["date"].endswith(" GMT"):
        return dict(entry, date=entry["date"][:-4] + " +0300")
    # This publisher emits legacy links even in its HTTPS feed.
    if source == "Yemen Online" and re.fullmatch(
            r"http://yemenonline\.info/[A-Za-z0-9%-]+/[0-9]+", entry.get("link") or ""):
        return dict(entry, link="https:" + entry["link"][5:],
                    title=(entry.get("title") or "").removeprefix("[").strip())
    if source == "Sudan Tribune" and not re.fullmatch(r"https://sudantribune[.]com/article/[0-9]+/?", entry.get("link") or ""):
        return dict(entry, link="")
    if source == "The Spectator Index":
        raw_desc = str(entry.get("desc") or "")
        # Drop pure multi-line stat/ranking trivia posts (>=3 "Name: Number" pairs with no clear news verb).
        pairs = re.findall(r"[A-Za-z][A-Za-z\s.'-]{1,28}:\s*\$?[\d,.]+%?", raw_desc)
        news_verb = re.search(r"\b(?:says?|said|reports?|warns?|announces?|strikes?|struck|kills?|killed|attack\w*|closes?|launches?|suspends?|signs?|cuts?|hikes?|falls?|rises?|drops?|halts?|seizes?|designates?|imposes?|approves?|orders?)\b", raw_desc, re.I)
        if len(pairs) >= 3 and not news_verb:
            return dict(entry, title="")
        t = entry.get("title") or raw_desc
        t = re.sub(r"[\U0001F1E0-\U0001FAFF\u2600-\u27BF\uFE0F]", "", plain(t))
        t = re.sub(r"^(?:BREAKING|JUST IN|URGENT|UPDATE|NEW|REPORT|WATCH)\s*[:\-–—]\s*", "", t, flags=re.I)
        t = re.sub(r"\s+", " ", t).strip(" ,;·")
        if len(t) > 220:
            t = t[:219].rsplit(" ", 1)[0].rstrip(" ·,;") + "…"
        return dict(entry, title=t, desc="", snippet="")
    return entry


def verified_mirror(entry, publisher):
    """A title credit alone is not proof that a Google result is the requested outlet."""
    host = FALLBACK_HOSTS[publisher]
    return (norm_src(entry.get("src")) == publisher
            and (entry.get("srcUrl") or "").rstrip("/") in {f"https://{host}", f"https://www.{host}"}
            and entry.get("link", "").startswith("https://news.google.com/rss/articles/"))


def valid_source_route(row):
    """Recheck retained links and route identity, including on a stale rebuild."""
    source, url = row.get("source", ""), row.get("url", "")
    if source in DIRECT_HOSTS and not verified_publisher_url(source, url):
        return False
    if source == "Sudan Tribune" and not publisher_entry(source, {"link": url})["link"]:
        return False
    if "recoveryFeed" not in row:
        return "recoveryArea" not in row and source not in {"Radio Tamazuj", "Africanews"}
    key = row["recoveryFeed"]
    feed = RECOVERY_FEEDS.get(key) if isinstance(key, str) else None
    if not feed or not isinstance(url, str):
        return False
    name, route, label, grade = feed
    if route in GN_FALLBACK:
        return (source == GN_FALLBACK[route] + " (via Google News)" and "recoveryArea" not in row
                and url.startswith("https://news.google.com/rss/articles/"))
    area = row.get("recoveryArea")
    if route == recovery.KHALEEJ and area == "Business":
        label = "business"
    return (source == name and row.get("label") == label and row.get("grade") == grade
            and area in recovery.ROUTES[route][3] and url and recovery.article(route, url) == url
            and recovery.scope(route, url, row["title"], [area]) == area)


def fallback_health(health):
    """Show recovery attempts on the original row without clearing its failure or rest."""
    by_name = {f[0]: health[feed_key(f)] for f in FEEDS
               if f[0] in FALLBACK_HOSTS and feed_key(f) in health}
    for feed in FEEDS:
        name = GN_FALLBACK.get(feed[1])
        if name not in by_name:
            continue
        direct = by_name[name]
        direct.pop("fallback", None)
        key = feed_key(feed)
        row = health.setdefault(key, {"name": f"Google News backup for {name}"})
        row["standby"] = direct_healthy(name, health)
        if not row["standby"]:
            direct["fallback"] = {"feed": key, "status": row.get("status", "unknown"),
                                  "entries": row.get("entries", 0), "candidates": row.get("candidates", 0)}
            if row.get("error"):
                direct["fallback"]["error"] = row["error"]


def area_backups(health, now):
    """Activate once per route, using direct results including publishers in backoff."""
    failed = set()
    for feed in FEEDS:
        if feed[0] == "GN" or feed[1] in recovery.ROUTES:
            continue
        row = health.get(feed_key(feed), {})
        if row.get("fails") or row.get("status") in UNUSABLE_FEED_STATUSES:
            failed.add(recovery.trigger_name(feed))
            if feed[0] == "Khaleej Times":
                row["name"] = recovery.trigger_name(feed)
    for feed in FEEDS:
        if feed[1] not in recovery.ROUTES:
            continue
        route = recovery.activation(feed[1], failed)
        row = health.setdefault(feed_key(feed), {"name": feed[0]})
        row.pop("recovery", None)
        row.pop("validator", None)
        row["standby"] = not route
        if route:
            row["recovery"] = route
            if due(feed, health, now):
                yield feed


def recovery_results(health, items, now, publish):
    """Credit only surviving route reports, separating retained rows from arrivals."""
    for key, row in health.items():
        route = row.get("recovery") or row.get("fallback")
        if not route:
            continue
        if not publish:
            route.update(wire=None, added=None)
            continue
        selected = [x for x in items if x.get("recoveryFeed") == route.get("feed", key)
                    and ("areas" not in route or x.get("recoveryArea") in route["areas"])]
        route.update(wire=len(selected), added=sum(x.get("firstSeenAt") == iso(now) for x in selected))


def fetch_batch(active, caches, direct, aggregator):
    """Isolate the shared provider and consume results in stable catalog order."""
    tasks = {feed: direct.submit(get, feed, caches[feed]) for feed in active if feed[0] != "GN"}
    shared = [feed for feed in active if feed[0] == "GN"]
    failures = 0
    for offset in range(0, len(shared), 2):
        pair = shared[offset:offset+2]
        for feed in pair:
            tasks[feed] = aggregator.submit(get, feed, caches[feed])
        for feed in pair:
            _, entries, error = tasks[feed].result()
            if entries is None and re.search(r"HTTPError (?:429|503)\b", error):
                failures += 1
            else:
                failures = 0
        if failures >= 4:
            break
    for feed in active:
        yield tasks[feed].result() if feed in tasks else (feed, None, "provider-deferred")
    return failures >= 4


def collect(now, health, background=None):
    """Read every feed. Explainers that leave the wire are added to `background` when a list is given."""
    items, reachable = [], 0
    active = [f for f in FEEDS if f[1] not in GN_FALLBACK and f[1] not in recovery.ROUTES and due(f, health, now)]
    deferred = 0
    with ThreadPoolExecutor(14) as direct, ThreadPoolExecutor(2) as aggregator:
        caches = {}
        for feed in active:
            prior = (health.get(feed_key(feed)) or {}).get("validator") or {}
            at = to_utc(prior.get("at"))
            caches[feed] = dict(prior) if at and timedelta(0) <= now - at < timedelta(hours=1) else {}

        def results():
            # Decide from this run, including a first failure or recovery. A
            # provider outage must not cause another round of mirror requests.
            unavailable = yield from fetch_batch(active, caches, direct, aggregator)
            mirrors = [f for f in FEEDS if f[1] in GN_FALLBACK and wanted(f, health, now)]
            backups = list(area_backups(health, now))
            active.extend(backups + mirrors)
            scheduled = backups if unavailable else backups + mirrors
            caches.update((f, {}) for f in scheduled)
            yield from fetch_batch(scheduled, caches, direct, aggregator)
            if unavailable:
                yield from ((f, None, "provider-deferred") for f in mirrors)

        for f, entries, error in results():
            if error == "provider-deferred":
                deferred += 1
                stats = health.setdefault(feed_key(f), {})
                stats.pop("excluded", None)
                stats.update(name=stats.get("name", "Google News"), status="deferred",
                             deferredAt=iso(now), unchanged=False, candidates=0, entries=0,
                             error="Shared provider unavailable")
                continue
            name, url, label, grade = f[:4]
            keep = f[4] if len(f) > 4 else None
            note_health(f, health, now, entries is not None, error)
            stats = health[feed_key(f)]
            cache = caches[f]
            stats["unchanged"] = cache.pop("unchanged", False)
            if cache and url not in recovery.ROUTES:
                cache.setdefault("at", iso(now))
                stats["validator"] = cache
            else:
                stats.pop("validator", None)
            if not stats["unchanged"]:
                stats["entries"] = len(entries or [])
            if entries is None:
                stats.pop("excluded", None)
                stats.update(status="failed", candidates=0, invalidDates=0)
                continue
            reachable += 1
            open_query = name == "GN" and "site:" not in url
            keep = keep or (ANALYSIS_HOURS if label in ("analysis", "official") else KEEP_HOURS)
            cut = now - timedelta(hours=keep)
            if stats["unchanged"]:
                # A 304 confirms the document is unchanged, not that its
                # contents are still inside the rolling publication window.
                last = to_utc(stats.get("latestPublishedAt"))
                if last and last < cut:
                    stats.update(status="expired", candidates=0)
                    stats["excluded"] = {"expired": stats.get("entries", 0) - stats.get("invalidDates", 0)}
                continue
            before, invalid, latest = len(items), 0, None
            excluded = defaultdict(int)
            for it in entries:
                it = publisher_entry(name, it)
                d = to_utc(it.get("date"))
                if not d or d > now + PUBLICATION_SKEW:
                    invalid += 1
                    continue
                latest = max(latest, d) if latest else d
                if d < cut:
                    excluded["expired"] += 1
                    continue
                if url in recovery.ROUTES:
                    it = dict(it, link=recovery.article(url, it.get("link") or ""))
                if (not canonical_url(it.get("link"))
                        or name in DIRECT_HOSTS and not verified_publisher_url(name, it.get("link"))):
                    excluded["invalidLink"] += 1
                    continue
                title = clean(it.get("title"), 300)
                desc = report_summary(it.get("desc"), title, it.get("link", ""))
                src, lab, gr = name, label, grade
                route = {}
                if url in recovery.ROUTES:
                    area = recovery.scope(url, it["link"], title, stats["recovery"]["areas"])
                    if not area:
                        excluded["outsideGap"] += 1
                        continue
                    route = {"recoveryFeed": feed_key(f), "recoveryArea": area}
                    if url == recovery.KHALEEJ and area == "Business":
                        lab = "business"
                if name == "GN":
                    if url in GN_FALLBACK:
                        route = {"recoveryFeed": feed_key(f)}
                    raw_src = it.get("src") or (title.rsplit(" - ", 1)[-1] if " - " in title else "Google News")
                    if title.endswith(" - " + raw_src):
                        title = title[: -len(raw_src) - 3]
                    src_base = norm_src(raw_src)
                    publisher = GN_FALLBACK.get(url)
                    if ((publisher and src_base != publisher)
                            or (src_base in FALLBACK_HOSTS and not verified_mirror(it, src_base))
                            or (src_base in {"+972 Magazine", "News of Bahrain", "The North Africa Post"} and not publisher)
                            or BLOCKED_SRC.search(src_base) or (open_query and src_base not in TRUSTED_OUTLETS)
                            or site_bundle_stray(url, src_base)):
                        excluded["publisher"] += 1
                        continue
                    desc = ""
                    gr = RELIABLE.get(src_base, "C3")
                    lab = "analysis" if label == "analysis" else gn_label(src_base)
                    src = src_base + " (via Google News)"
                if not reader_safe_title(title) or not editorial_keep(title, src):
                    excluded["editorial"] += 1
                    continue
                if wire_noise(title, lab) or (desc and PODCAST_SUMMARY.search(desc)):
                    excluded["features"] += 1
                    if background is not None and wire_background(title, lab) and relevance_keep(title, src, it.get("link", ""), desc, lab):
                        background.append(background_row({"title": title, "source": src, "url": it.get("link", ""),
                                                          "publishedAt": iso(d), "theatre": classify_theatre(title, desc),
                                                          "tag": report_tag(title, desc)}))
                    continue
                # The title must name the region (or a global energy driver) and clear the topic score.
                keep_report, reason = relevance_decision(title, src, it.get("link", ""), desc, lab)
                if not keep_report:
                    excluded["lowScore" if reason.startswith("score=") else reason] += 1
                    continue
                tg = report_tag(title, desc)
                th = classify_theatre(title, desc)
                items.append({
                    "t": iso(d),
                    "publishedAt": iso(d),
                    "title": title,
                    "source": src,
                    "label": lab,
                    "url": it.get("link", ""),
                    "theatre": th,
                    "tag": tg,
                    "weight": 2 if (tg == "Conflict" and gr and gr[0] in "AB") else 1,
                    "summary": desc,
                    # Only compare the exact cleaned candidate before editorial
                    # filtering. Never use this transient digest as evidence.
                    **({"_filteredSummary": summary_fingerprint(summary_candidate(it["desc"], title))}
                       if name != "GN" and it.get("desc") and not desc else {}),
                    **({"snippet": it["snippet"]} if name != "GN" and it.get("snippet")
                       and not LIVE_COVERAGE_PATH.search(urlsplit(it.get("link", "")).path) else {}),
                    "grade": gr or "C3",
                    "alsoReportedBy": [],
                    "reportingOrigin": reporting_origin(src, it.get("desc") or ""),
                    **route,
                    "auto": True,
                    **({"contentOnly": True} if it.get("contentOnly") else {}),
                    **({"gnSite": True} if name == "GN" and not open_query else {}),
                    **({"keepHours": keep} if keep != KEEP_HOURS else {}),
                })
            stats["candidates"] = len(items) - before
            stats["invalidDates"] = invalid
            stats["latestPublishedAt"] = iso(latest) if latest else None
            stats["excluded"] = dict(excluded)
            bad_links = (name in DIRECT_HOSTS or url in recovery.ROUTES) and excluded.get("invalidLink", 0)
            stats["status"] = ("empty" if not entries else "all-undated" if invalid == len(entries)
                               else "expired" if latest and latest < cut
                               else "invalid-links" if bad_links and bad_links == len(entries) - invalid - excluded.get("expired", 0)
                               else "partial-undated" if invalid else "filtered" if not stats["candidates"] else "ok")
            # A more recent invalid link must not keep an older valid report
            # current on a subsequent 304. Reparse mixed documents as well.
            if invalid or bad_links:
                stats.pop("validator", None)
    fallback_health(health)
    # A general search or ordinary publisher section already delivered this URL.
    ordinary = {canonical_url(x["url"]) for x in items if "recoveryFeed" not in x}
    items = [x for x in items if "recoveryFeed" not in x or canonical_url(x["url"]) not in ordinary]
    return items, reachable, len(active) - deferred


STOP = set("""a an the and or of to in on for with by at from as is are was were be been has have had will would
could should may might after before over under into about amid says said say new its it this that than more
than also not no up out off how why what who when where which while report reports reported""".split())


@lru_cache(maxsize=4096)
def title_tokens(title):
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’]s\b", "", (title or "").lower()))
    return frozenset(w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if len(w) > 2 and w not in STOP)


SITE_OUTLETS = {
    "khaleejtimes.com": {"Khaleej Times"}, "zawya.com": {"Zawya"}, "english.alarabiya.net": {"Al Arabiya English", "Al Arabiya"},
    "saudigazette.com.sa": {"Saudi Gazette"}, "thepeninsulaqatar.com": {"The Peninsula"}, "timesofoman.com": {"Times of Oman"},
    "gdnonline.com": {"Gulf Daily News"}, "kuwaittimes.com": {"Kuwait Times"}, "dohanews.co": {"Doha News"},
    "today.lorientlejour.com": {"L'Orient Today", "L'Orient-Le Jour"}, "jordantimes.com": {"Jordan Times"}, "rudaw.net": {"Rudaw"},
    "english.ahram.org.eg": {"Ahram Online"}, "home.treasury.gov": {"U.S. Department of the Treasury", "Treasury"},
    "ofac.treasury.gov": {"U.S. Department of the Treasury", "Treasury", "OFAC"},
    "breakingdefense.com": {"Breaking Defense"}, "thedefensepost.com": {"The Defense Post"}, "defensenews.com": {"Defense News"},
    "crisisgroup.org": {"Crisis Group"}, "mei.edu": {"Middle East Institute"}, "washingtoninstitute.org": {"The Washington Institute"},
    "agsi.org": {"AGSIW"}, "carnegieendowment.org": {"Carnegie Endowment"}, "ecfr.eu": {"ECFR"}, "chathamhouse.org": {"Chatham House"},
    "atlanticcouncil.org": {"Atlantic Council"},
}


def site_bundle_stray(url, src_base):
    """A Google News query that bundles several site: terms may only return those sites' own outlets, so a
    stray syndicated outlet cannot ride in. Bundles that name a site we do not map are not checked."""
    sites = re.findall(r"site:([\w.-]+)", url)
    if len(sites) < 2 or any(site not in SITE_OUTLETS for site in sites):
        return False
    return src_base not in set().union(*(SITE_OUTLETS[site] for site in sites))


def off_topic(url, title):
    """Cheap title and URL-path screen used by the offline fallback. relevance_keep() is the full gate."""
    if GENERIC_HEADLINE.fullmatch(title.strip()):
        return True
    if EXCEPTION.search(title):
        return False
    return _path_denied(url) or bool(NOISE.search(title))


def grade_rank(x):
    g = x.get("grade") or "C3"
    return ("ABCDEF".find(g[0]) if g[0] in "ABCDEF" else 9, g[1:] or "9",
            1 if x.get("source", "").endswith(" (via Google News)") else 0)


def conflict(left, right):
    a, b = UKMTO_NOTICE.match(left), UKMTO_NOTICE.match(right)
    # An issuer's numbered record is its own source thread. Even a likely
    # match to press coverage is a reading link, never corroboration.
    if (a or b) and not (a and b and a[1] == b[1]):
        return True
    # Do not let a running total seed a cluster through the background clause
    # after "since". A timeline may still present totals alongside individual incidents.
    if claims.period_toll(left) != claims.period_toll(right) and claims.TARGET_ACTION.search(
            right if claims.period_toll(left) else left):
        return True
    return location_conflict(left, right) or headline_conflict(left, right) or claims.different_targets(left, right)


def group_stories(items, window_hours=36):
    """Group reports of the same event under one story id. The strongest report lists the other outlets
    under alsoReportedBy. Copies from the same outlet (repeats, or a Google News mirror of an article we
    already have directly) are dropped; every other outlet's report is kept intact."""
    gn = " (via Google News)"
    stories, out = [], []
    first_seen = {}

    def record_arrival(key, row):
        seen = row.get("firstSeenAt") or row["t"]
        first_seen[key] = min(first_seen.get(key, seen), row.get("storyFirstSeenAt") or seen, seen)

    index = defaultdict(int)
    newest_first = sorted(items, key=lambda item: item["t"], reverse=True)
    for x in sorted(newest_first, key=grade_rank):
        toks, t = title_tokens(x["title"]), to_utc(x["t"])
        base = x["source"].replace(gn, "")
        story, best = None, 0.0
        if len(toks) >= 3:
            # A Jaccard score of .45 requires at least two shared words for a 3+ word title.
            # A title with n words needs at least ceil(.45*n) shared words because
            # the union cannot be smaller than n. Count matches in parallel.
            required = math.ceil(.45 * len(toks))
            shared = [0] * required
            for word in toks:
                mask = index[word]
                if not mask:
                    continue
                for j in range(required - 1, 0, -1):
                    shared[j] |= shared[j - 1] & mask
                shared[0] |= mask
            candidates = shared[-1]
            while candidates:
                bit = candidates & -candidates
                candidates ^= bit
                st = stories[bit.bit_length() - 1]
                if abs((st["t"] - t).total_seconds()) > window_hours * 3600:
                    continue
                sim = 0.0
                for other in st["toks"]:
                    overlap = len(toks & other)
                    sim = max(sim, overlap / (len(toks) + len(other) - overlap))
                if sim >= 0.45 and sim > best and compatible_incidents(toks, st["toks"][0]) and not any(
                        conflict(x["title"], title) for title in st["titles"]):
                    story, best = st, sim
        if story and best >= 0.45:
            lead = story["lead"]
            lead_base = lead["source"].replace(gn, "")
            # Only true copies are folded: the same outlet twice, or its Google News mirror. Other outlets'
            # reports stay as separate articles so the event view can count them as evidence.
            # A generic headline cannot consume the first report identifying
            # a city. Keep it in the story so later reports must agree with it.
            site, group = incident_site(x["title"]), leader_group(x["title"])
            dup = any(b == base and (not site or site == incident_site(title))
                      and (not group or group == leader_group(title))
                      and (len(toks & m) / len(toks | m) >= 0.75 or
                           (src.endswith(gn) != x["source"].endswith(gn) and len(toks & m) / len(toks | m) >= 0.5))
                      for m, b, src, title in zip(story["toks"], story["bases"], story["sources"], story["titles"]))
            also = lead.setdefault("alsoReportedBy", [])
            if base != lead_base and base not in also:
                also.append(base)
            # A stronger lead or a direct copy can replace an earlier mirror.
            # Preserve the original arrival even when that mirror is folded.
            if dup:
                record_arrival(lead["story"], x)
                continue
            x["story"] = lead["story"]
            x["alsoReportedBy"] = [s for s in x.get("alsoReportedBy", []) if s != base]
            for word in toks:
                index[word] |= 1 << story["pos"]
            story["titles"].append(x["title"])
            story["toks"].append(toks); story["bases"].append(base); story["sources"].append(x["source"])
            out.append(x)
            continue
        x["story"] = hashlib.sha1(canonical_url(x.get("url", "")).encode()).hexdigest()[:10]
        for word in toks:
            index[word] |= 1 << len(stories)
        stories.append({"pos": len(stories), "titles": [x["title"]], "lead": x, "t": t, "toks": [toks], "bases": [base], "sources": [x["source"]]})
        out.append(x)
    sizes = {}
    for x in out:
        record_arrival(x["story"], x)
        sizes[x["story"]] = sizes.get(x["story"], 0) + 1
    for x in out:
        x["storyFirstSeenAt"] = first_seen[x["story"]]
        x["storySize"] = max(sizes[x["story"]], 1 + len(x.get("alsoReportedBy") or []))
    return sorted(out, key=lambda x: x["t"], reverse=True)


def _sanitize_also(lst, lead_base):
    out = []
    for raw in lst or []:
        s = norm_src(str(raw).replace(" (via Google News)", ""))
        if s and s != lead_base and not BLOCKED_SRC.search(s) and s not in out:
            out.append(s)
    return out


def canonical_url(value):
    return _canonical(value) if isinstance(value, str) else ""


@lru_cache(maxsize=4096)
def _canonical(value):
    try:
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            return ""
        query = urlencode([(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
                           if not k.lower().startswith(("utm_", "at_"))])
        return urlunsplit((url.scheme, url.netloc.lower(), url.path, query, ""))
    except (TypeError, ValueError):
        return ""


class Holds(set):
    """Held URLs, plus hashed titles so a mirror of a held story (e.g. a Google News copy) is withheld too."""

    def __init__(self, urls=(), titles=()):
        super().__init__(urls)
        self.titles = set(titles)


def title_key(title):
    """Stable hash of a headline without its trailing publisher credit; empty for very short titles."""
    text = re.sub(r"\s+[-|–—]\s+[^-|–—]{2,60}$", "", str(title or ""))
    text = re.sub(r"[^a-z0-9\u0600-\u06ff]+", "", text.lower())
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16] if len(text) >= 12 else ""


def held_news_urls():
    """Read operator-only holds injected by the scheduled workflows."""
    values = json.loads(os.environ.get("MENA_HELD_NEWS_URLS") or "[]")
    if not isinstance(values, list) or not all(isinstance(url, str) and moderation_url(url) for url in values):
        raise ValueError("Invalid MENA_HELD_NEWS_URLS")
    urls = {moderation_url(url) for url in values}
    titles = set()
    if urls:
        try:
            with open(FEED_OUT, encoding="utf8") as source:
                published = json.load(source)
            titles.update(k for k in published.get("heldTitleKeys", []) if isinstance(k, str))
            for item in published.get("items", []):
                key = moderation_url(item.get("url"))
                if key in urls or key.split("#", 1)[0] in urls:
                    titles.add(title_key(item.get("title")))
        except (OSError, ValueError, AttributeError):
            pass
        titles.discard("")
    return Holds(urls, titles)


def moderation_url(url):
    key = canonical_url(url)
    fragment = urlsplit(url).fragment if key else ""
    return key + "#" + fragment if fragment else key


def moderation_revision(holds):
    """An opaque compatibility token for snapshots filtered under the same URL policy."""
    return hashlib.sha256(json.dumps(sorted(holds), separators=(",", ":")).encode()).hexdigest() if holds else ""


def contested_urls(feed, archive=None):
    """Keep a disputed wire account out of automated assessments, including duplicate inputs."""
    keys = {e["key"] for e in feed.get("events", []) if e.get("key")
            and (e.get("evidence") or {}).get("status") == "disputed"}
    return {moderation_url(row["url"]) for source in (feed, archive or {}) for row in source.get("items", [])
            if row.get("url") and (row.get("contested") or row.get("eventKey") in keys)}


def news_url_allowed(item, holds):
    key = moderation_url(item.get("url"))
    if key in holds or key.split("#", 1)[0] in holds:
        return False
    titles = getattr(holds, "titles", None)
    return not (titles and title_key(item.get("title")) in titles)


def mentions_held(value, holds):
    """True when any object with a "url" anywhere inside ``value`` is held. Used to withdraw published
    documents (drafts, level checks, desk rows) that cite a story which was held after they were written."""
    if not holds:
        return False
    if isinstance(value, dict):
        if isinstance(value.get("url"), str) and not news_url_allowed(value, holds):
            return True
        return any(mentions_held(item, holds) for item in value.values())
    if isinstance(value, list):
        return any(mentions_held(item, holds) for item in value)
    return False


def reporting_origin(source, desc):
    # Keep in sync with wire-clusters.js reportingOrigin. Require a credit,
    # not a sentence about an agency ("Reuters reports ...").
    agencies = {"ap": "Associated Press", "ap news": "Associated Press", "associated press": "Associated Press",
                "the associated press": "Associated Press", "reuters": "Reuters", "reuters world": "Reuters",
                "reuters business": "Reuters", "afp": "AFP", "agence france-presse": "AFP"}
    name = re.sub(r"\s*\(via Google News\)\s*$", "", source or "", flags=re.I).strip().lower()
    if name in agencies:
        return agencies[name]
    lead = clean(desc, 240)
    agency = r"AP(?: News)?|(?:The )?Associated Press|Reuters|AFP|Agence France-Presse"
    credit = re.match(rf"^(?:by )?({agency})(?: staff)?(?:$|\s*(?:[–—:]|-(?![a-z])))", lead, re.I)
    if credit:
        return agencies[credit[1].lower()]
    # Wire feeds flatten datelines, including "Tel Aviv, Israel AP —".
    # Allow named bylines before a dateline, but never search later prose.
    mark = re.search(rf"(?:^| )(?:\(({agency})\)|({agency}))\s*(?:[–—:]|-(?![a-z]))", lead, re.I)
    if not mark:
        return ""
    prefix = lead[:mark.start()]
    if re.fullmatch(r"B[yY] (?:[A-Z][\w.’'-]* ){0,5}[A-Z][\w.’'-]*,", prefix):
        return agencies[(mark[1] or mark[2]).lower()]
    if re.search(r"\b(?:according|told|tells|cites?|citing|quoted?|says?|said|via|from|per|to|photo|image|interview)\b", prefix, re.I):
        return ""
    prefix = re.sub(r"^B[yY] (?:[\w.’'-]+,? ){1,16}?(?=[A-Z]{3,}\b)", "", prefix)
    place = r"[A-Z][A-Za-z.’'-]*(?:[, /]+[A-Z][A-Za-z.’'-]*){0,7}"
    dateline = rf"(?:{place},? )?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.? \d{{1,2}}(?:, \d{{4}})?"
    if not prefix or re.fullmatch(rf"{place}|{dateline}", prefix):
        return agencies[(mark[1] or mark[2]).lower()]
    return ""


def context_priority(rows, excluded):
    """Measure unique direct reports in this edition, before outlet caps."""
    from news_evidence import extract_update
    totals, usable, eligible = defaultdict(int), defaultdict(int), set()
    seen = set()
    for row in rows:
        url, source = row["url"], row["source"]
        if url in seen or url in excluded or source.endswith(" (via Google News)"):
            continue
        seen.add(url)
        totals[source] += 1
        try:
            excerpt, _ = extract_update(row)
        except ValueError:
            continue
        if excerpt:
            eligible.add(url)
            usable[source] += 1
    # A small sample cannot win on rate alone. Never boost a bare headline.
    return {r["url"]: (usable[r["source"]] / (totals[r["source"]] + 10)
                       if totals[r["source"]] >= 5 else 0)
            for r in rows if r["url"] in eligible}


def prefer_context(rows, priority):
    """Reorder only comparable slots. Preserve newest direct report per outlet."""
    result, slots, seen = list(rows), defaultdict(list), set()
    for i, row in enumerate(rows):
        source = row["source"]
        if source not in seen:
            seen.add(source)
            continue
        if row.get("label") != "regional":
            continue
        slots[row["t"][:13], grade_rank(row), row.get("weight")].append(i)
    for indices in slots.values():
        ordered = sorted((rows[i] for i in indices),
                         key=lambda r: priority.get(r["url"], -1), reverse=True)
        for i, row in zip(indices, ordered):
            result[i] = row
    return result


# Headline mentions only. A background reference in a summary should never
# make a missing country appear covered when allocating the wire budget.
WIRE_COUNTRIES = frozenset("AE SA QA KW OM BH EG IQ IR IL JO LB LY MA PS SD SY TN TR DZ YE".split())


def direct_countries(row):
    if row.get("label") not in {"regional", "global", "business"} or row["source"].endswith(" (via Google News)"):
        return set()
    return WIRE_COUNTRIES.intersection(tag_geo(row["title"])[0])


def gulf_floor(selected, capped_out, keep=lambda row: False):
    """Give Gulf-state reports up to a tenth of the wire when the size limit pushed them out.

    The wire is filled newest first, so on a heavy war-news day a day-old report about Kuwait, Oman or Bahrain loses
    its place to the hundredth headline of the hour. The space comes from the outlets with the most reports, oldest
    first, and only from rows that name no Gulf state. Age, relevance and per-outlet limits have already been applied."""
    names_gulf = lambda row: bool(GCC_STATES.intersection(tag_geo(row["title"])[0]))
    outlet = lambda row: row["source"].removesuffix(" (via Google News)")
    queue = defaultdict(list)
    # War reports already fill the wire, so markets, energy and politics go first.
    for row in sorted(capped_out, key=lambda row: row.get("tag") == "Conflict"):
        for country in sorted(GCC_STATES.intersection(tag_geo(row["title"])[0])):
            queue[country].append(row)
    # Round-robin by state, least-covered first, so the UAE and Saudi Arabia do not take every place.
    held = {c: sum(c in tag_geo(row["title"])[0] for row in selected) for c in GCC_STATES}
    limit, chosen = max(1, MAX_ITEMS // 10), []
    while len(chosen) < limit and any(queue.values()):
        country = min((c for c in queue if queue[c]), key=lambda c: (held[c], c))
        row = queue[country].pop(0)
        if any(row["url"] == x["url"] for x in chosen):
            continue
        chosen.append(row)
        held[country] += 1
    if not chosen:
        return selected
    counts = defaultdict(int)
    for row in selected:
        counts[outlet(row)] += 1
    out = list(selected)
    for i in reversed(range(len(out))):
        if not chosen:
            break
        if counts[outlet(out[i])] > 5 and not names_gulf(out[i]) and not keep(out[i]):
            counts[outlet(out[i])] -= 1
            out[i] = chosen.pop(0)
    return out


def archive_arrivals(archive, now, holds):
    """Recover observation times only, never reports or annotations from the archive."""
    if (holds or not isinstance(archive, dict) or archive.get("version") != 1
            or archive.get("curatedOnly") or archive.get("moderationRevision")
            or not isinstance(archive.get("items"), list)):
        return {}
    cutoff = now - timedelta(days=7)
    arrivals = {}
    for row in archive["items"]:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                for k in ("source", "title", "url", "t", "firstSeenAt")):
            continue
        url = canonical_url(row["url"])
        try:
            published, seen = (datetime.fromisoformat(row[k].replace("Z", "+00:00")) for k in ("t", "firstSeenAt"))
            if not url or not (cutoff <= published <= now and cutoff <= seen <= now):
                continue
            stamp = iso(seen.astimezone(timezone.utc))
        except (TypeError, ValueError, OverflowError):
            continue
        key = (url, row["source"], row["title"])
        arrivals[key] = min(arrivals.get(key, stamp), stamp)
    return arrivals


def merge(new, old, now, reviews=None, blocked=(), *, arrivals=None, filtered_summaries=None):
    byurl = {}
    old = [row for row in old if valid_source_route(row)]
    seen_urls = {canonical_url(row.get("url")): row for row in old}
    for raw in old + [row for row in new if valid_source_route(row)]:
        url = canonical_url(raw.get("url", ""))
        d = to_utc(raw.get("publishedAt") or raw.get("t"))
        hours = ANALYSIS_HOURS if raw.get("label") in ("analysis", "official") else KEEP_HOURS
        cut = now - timedelta(hours=raw.get("keepHours") or hours)
        if not url or not d or d < cut or d > now + PUBLICATION_SKEW:
            continue
        title = clean(raw.get("title"), 300)
        raw_source = raw.get("source", "")
        is_gn = raw_source.endswith(" (via Google News)")
        src_base = norm_src(raw_source[: -len(" (via Google News)")] if is_gn else raw_source)
        if not reader_safe_title(title) or BLOCKED_SRC.search(src_base):
            continue
        if not editorial_keep(title, src_base):
            continue
        if is_gn and not raw.get("gnSite") and src_base not in TRUSTED_OUTLETS:
            continue
        desc = "" if is_gn else report_summary(raw.get("summary"), title, url)
        if not relevance_keep(title, src_base, url, desc, raw.get("label") or ""):
            continue
        tg = report_tag(title, desc)
        th = classify_theatre(title, desc)
        if is_gn:
            gr = RELIABLE.get(src_base, "C3")
            lab = "analysis" if raw.get("label") == "analysis" else gn_label(src_base)
            src = src_base + " (via Google News)"
        else:
            gr = raw.get("grade") or "C3"
            lab = "state" if src_base in STATE else "partisan" if src_base in PARTISAN else (raw.get("label") or "regional")
            src = src_base
        x = dict(raw)
        filtered_input = x.pop("_filteredSummary", None)
        # An amended article can keep its URL. Only story_context may restore
        # model-derived text after checking the current report and cluster.
        if x.get("auto", True) and x.get("whyBy") in (None, "ai"):
            for key in ("why", "whyBy", "tagBy", "theatreBy", "aiOverrides"):
                x.pop(key, None)
        previous = seen_urls.get(url)
        # Re-reading a retained ordinary article through a backup is not a rescue.
        if previous and not previous.get("recoveryFeed") and previous.get("source") == src:
            x.pop("recoveryFeed", None)
            x.pop("recoveryArea", None)
        x["firstSeenAt"] = (previous or {}).get("firstSeenAt") or raw.get("firstSeenAt") or iso(now)
        # Continuing URLs keep their original clock across edits. After a gap
        # require the same publisher and headline as well, since URLs get reused.
        if not previous and arrivals and (seen := arrivals.get((url, src, title))):
            x["firstSeenAt"] = min(x["firstSeenAt"], seen)
        # Nor can Google News date an article later than the day the wire first carried it.
        if is_gn and (first := to_utc(x["firstSeenAt"])) and first < d:
            d = first
            if d < cut:
                continue
            x.update({"publishedAt": iso(d)} if "publishedAt" in x else {})
        if (previous or {}).get("storyFirstSeenAt"):
            x["storyFirstSeenAt"] = previous["storyFirstSeenAt"]
        x.pop("regulator", None)
        x.update({
            "title": title,
            "t": iso(d),
            "source": src,
            "label": lab,
            "theatre": th,
            "tag": tg,
            "summary": desc,
            "grade": gr,
            "weight": 2 if (tg == "Conflict" and gr and gr[0] in "AB") else 1,
            "alsoReportedBy": _sanitize_also(raw.get("alsoReportedBy"), src_base),
        })
        if filtered_summaries is not None:
            # Only the winning URL version can establish local removal. Never
            # infer unchanged input from a snippet or an empty new description.
            filtered_summaries.discard(url)
            if (previous and not desc and not is_gn and previous.get("summary")
                    and previous.get("title") == title and previous.get("source") == src
                    and (previous["summary"] == raw.get("summary")
                         or filtered_input and filtered_input == summary_fingerprint(previous["summary"]))):
                filtered_summaries.add(url)
        byurl[url] = x
    # A newly specific headline can split an old story. Rebuild credits
    # and arrival times using the reports that remain on each side.
    identities = defaultdict(set)
    for url, previous in seen_urls.items():
        story = previous.get("story")
        if story:
            for row in (previous, byurl.get(url)):
                for identify in (incident_site, leader_group):
                    if row and (value := identify(row.get("title"))):
                        identities[story, identify].add(value)
    split = {story for (story, _), names in identities.items() if len(names) > 1}
    if split:
        for url, row in byurl.items():
            if seen_urls.get(url, {}).get("story") in split:
                row["alsoReportedBy"] = []
                row.pop("storyFirstSeenAt", None)
    # Keep each article intact. The event view can group reports without
    # overwriting publication dates or discarding the original URLs.
    # Reconcile retained aggregator copies with newly arrived originals as well.
    # Limit alternatives first. A rejected original cannot supersede a Google copy.
    current = {canonical_url(x["url"]) for x in new if x.get("recoveryArea")}
    reports = recovery.limit(byurl, current)
    originals = {x["source"] for x in reports if not x["source"].endswith(" (via Google News)")}
    out = group_stories(prefer_direct(reports, originals))
    if reviews is not None:
        out = prefer_context(out, context_priority(out, set(blocked) | set(reviews)))
    if reviews:
        from news_evidence import review_anchor_version, wire_source_version

        def reviewed(row):
            review = reviews.get(row["url"])
            if not review:
                return False
            anchor = review["anchor"]
            if "contentVersion" in anchor:
                return review_anchor_version(row) == anchor["contentVersion"]
            return wire_source_version(row) == anchor.get("version")

        # Give exact, current anchors first access to the same bounded slots.
        # The output stays chronological and prepare() still checks the final lead.
        out.sort(key=reviewed, reverse=True)
    # Slower material (analysis and official notices) has its own allowance so a busy news day
    # cannot push it out of the file.
    is_slow = lambda x: x.get("keepHours") or x.get("label") in ("analysis", "official")
    slow = [x for x in out if is_slow(x)][:MAX_SLOW]
    out = [x for x in out if not is_slow(x)]
    capped, per, gn_c3 = [], {}, 0
    for x in out:
        if x.get("source", "").endswith(" (via Google News)") and x.get("grade") == "C3":
            if gn_c3 >= MAX_GN_C3:
                continue
            gn_c3 += 1
        k = x["source"].removesuffix(" (via Google News)")
        per[k] = per.get(k, 0) + 1
        # Limit high-volume state feeds and secondary aggregators so they cannot crowd out local reporting.
        if per[k] <= (8 if x.get("label") == "state" or is_secondary_aggregator(x) else PER_SOURCE):
            capped.append(x)
    # A busy news cycle can otherwise evict every article from a lower-volume
    # regional publisher. Redistribute at most 5% of slots in round-robin
    # order, up to five reports per outlet. Keep current review anchors and
    # the same age limits. Never displace a publisher's sole direct report.
    if len(capped) > MAX_ITEMS:
        ranked = capped
        selected = capped[:MAX_ITEMS]
        def local(row):
            return row.get("label") == "regional" and not row["source"].endswith(" (via Google News)")

        counts = defaultdict(int)
        for row in selected:
            if local(row):
                counts[row["source"]] += 1
        # Give a missing country one direct report before allocating extra
        # slots per outlet. This uses the same 5% pool and existing caps.
        first, countries = {}, {}
        for i, row in enumerate(selected):
            if not row["source"].endswith(" (via Google News)"):
                first.setdefault(row["source"], i)
            for country in direct_countries(row):
                countries.setdefault(country, i)
        protected = set(first.values())
        if MAX_ITEMS > len(WIRE_COUNTRIES):
            protected.update(countries.values())
        missing = set(WIRE_COUNTRIES).difference(countries)
        reserve = []
        for row in capped[MAX_ITEMS:]:
            added = missing.intersection(direct_countries(row)) if missing else set()
            if added:
                reserve.append((-1, row))
                missing.difference_update(added)
            elif local(row) and counts[row["source"]] < 5:
                reserve.append((counts[row["source"]], row))
            else:
                continue
            counts[row["source"]] += 1
        replacements = iter(row for _, row in sorted(reserve, key=lambda pair: pair[0])[:max(1, MAX_ITEMS // 20)])
        for i in reversed(range(len(selected))):
            row = selected[i]
            if i in protected or (reviews and reviewed(row)):
                continue
            replacement = next(replacements, None)
            if replacement is None:
                break
            selected[i] = replacement
        held_urls = {row["url"] for row in selected}
        sole = {selected[i]["url"] for i in protected}
        capped = gulf_floor(selected, [row for row in ranked if row["url"] not in held_urls],
                            keep=lambda row: row["url"] in sole or bool(reviews and reviewed(row)))
    return sorted(capped[:MAX_ITEMS] + slow, key=lambda x: x["t"], reverse=True)


# ---------------------------------------------------------------------------------------------------------------
# Wire intelligence: country and entity tagging, severity, source type, event clustering (additive, optional fields).
# ---------------------------------------------------------------------------------------------------------------
GAZETTEER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gazetteer.json")
# Keep the existing briefing leaders intact. Budget the rest for evidence,
# including quieter theatres and official releases that rarely win by volume.
BRIEFING_EVENTS = 60
MAX_EVENTS = 160
MAX_COUNTRIES = 6
# Gulf states are principals in most regional stories, but only about one feed item in six names one.
# Events that involve a GCC state rank a little higher. This is a ranking nudge only: it never admits an item,
# so the relevance filter and the source grades are unchanged.
GCC_STATES = frozenset({"AE", "SA", "QA", "KW", "OM", "BH"})
GCC_RANK_FACTOR = 1.15
# The terminal's readers follow what moves Gulf and MENA risk and markets: deal teams, risk analysts, energy and
# shipping desks. An event is "material" for them when it is one of the kinds below and is well sourced. Material
# events rank higher on Today and are listed in "What changed". Like the GCC nudge, this never admits an item.
NO_STEP_HOURS = 12
# Most credit goes to the second independent origin. Five or more cannot double a story’s weight.
ORIGIN_FACTORS = (1.0, 1.0, 1.25, 1.33, 1.37, 1.40)
MATERIAL_RANK_FACTOR = 1.3
# Rate decisions that move Gulf funding costs: GCC banks, the Fed (the anchor for the pegs) and the larger regional banks.
RATE_SUBJECTS = GCC_STATES | {"US", "EG", "JO", "TR", "IL", "MA"}
MATERIAL_KINDS = {
    "gcc-security": "GCC security",
    "shipping-energy": "Shipping and energy",
    "rate-decision": "Rate decision",
    "sanctions": "Sanctions",
}
DESIGNATION = re.compile(r"\b(?:sanctions|sanctioned|imposes? (?:new )?sanctions|(?<!status )designat(?:es|ed|ion|ions)|blacklist(?:s|ed)|asset freeze|OFAC|OFSI)\b", re.I)
FORWARD_LOOKING = re.compile(r"\b(?:to sanction|to designate|plans?|considers?|weighs?|could|would|may|might|threatens?|calls? for|urges?)\b", re.I)


def material_kind(members, countries, theatre, tag_, sev, profile, lead=None):
    """Classify a clustered event as material for the terminal's readers, or return None.
    A material event needs an A or B grade report, or two independent newsrooms. The label describes the story the
    reader sees, so the kinetic and designation tests read the lead headline when one is given."""
    if profile and profile.get("type") == "rate-decision":
        if profile.get("stage") == "reported-result" and profile.get("subject") in RATE_SUBJECTS:
            return "rate-decision"
        return None
    reported = [m for m in members if m.get("label") != "analysis" and not ANALYSIS_TITLE.search(m.get("title", ""))]
    titles = [m.get("title", "") for m in reported]
    if not titles:
        return None
    if lead is not None:
        titles = [lead.get("title", "")]
    gcc = bool(GCC_STATES.intersection(countries))
    kinetic = any(re.search(r"\b" + KINETIC + r"\b", t, re.I) for t in titles)
    if gcc and sev >= 3 and kinetic and tag_ == "Conflict":
        return "gcc-security"
    if sev >= 4 and (theatre in {"hormuz", "redsea"} or tag_ in {"Shipping", "Energy"}) and (
            lead is None or ENERGY_OR_SHIPPING.search(titles[0]) or kinetic):
        return "shipping-energy"
    if tag_ == "Sanctions" and sev >= 3 and (gcc or "IR" in countries) and any(
            DESIGNATION.search(t) and not FORWARD_LOOKING.search(t) for t in titles):
        return "sanctions"
    return None


GULF_THEATRES = {"gulf", "hormuz", "redsea"}


def touches_gulf(kind, countries, theatre, profile=None):
    """True when a material event lands on the Gulf itself: a GCC state, Gulf waters and energy, or a rate decision
    that sets Gulf funding costs. Today leads with the best such event."""
    if kind == "rate-decision":
        return (profile or {}).get("subject") in GCC_STATES | {"US"}
    return bool(GCC_STATES.intersection(countries)) or theatre in GULF_THEATRES


OFF_THEATRE_RANK_FACTOR = 0.5   # see off_theatre()
EXPOSURE_FACTOR = {"gulf-direct": 1.35, "gulf-transmission": 1.15, "regional": 1.0}


ENERGY_OR_SHIPPING = re.compile(r"\b(?:oil|crude|Brent|LNG|gas field|refiner\w*|pipelines?|tankers?|shipping|vessels?|freight|OPEC\+?)\b", re.I)


# Oil prices and OPEC+ policy sit in the Gulf theatre, but a price headline that names no Gulf state is transmission.
OIL_POLICY = re.compile(r"\b(?:OPEC\+?|Brent|WTI|oil quota|production ceiling|output cut|crude price|oil price)s?(?!\w)", re.I)


def exposure_of(countries, theatre, tag_, assigned=True, title=""):
    """How directly a story touches the Gulf: gulf-direct (GCC territory, waters or assets), gulf-transmission
    (oil, shipping, Iran, the Red Sea route) or regional. An unmatched story's Gulf fallback theatre does not count."""
    if GCC_STATES.intersection(countries or ()) or (
            assigned and (theatre == "hormuz" or theatre == "gulf" and not OIL_POLICY.search(title or ""))):
        return "gulf-direct"
    if (assigned and theatre in {"redsea", "iran"}) or tag_ in {"Energy", "Shipping"} or "IR" in (countries or ()) \
            or ENERGY_OR_SHIPPING.search(title or ""):
        return "gulf-transmission"
    return "regional"


# A headline that reports what someone said establishes the statement, not the underlying incident.
ATTRIBUTION_VERB = r"(?:says?|said|claims?|claimed|alleges?|alleged|accuses?|accused|blames?|blamed|reports?|reported|confirms?|confirmed|denies|denied)"
TRAILING_SPEAKER = re.compile(r"[,:]\s*([^,;:]{2,40}?)\s+" + ATTRIBUTION_VERB + r"\s*$", re.I)
TRAILING_SAYS = re.compile(r"[,:]\s*(?:says?|said)\s+(?:a |an |the |new )?([^,;:]{2,40}?)\s*$", re.I)
# "Trump meets Israel's Eisenkot, says he has 'no immediate plan' on Iran": the tail is what the headline's subject said.
STATEMENT_TAIL = re.compile(r"^([A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+)?) (?:meets?|hosts?|visits?|unveils?|backs?|wraps?|welcomes?|receives?)\b.*,\s*says?\s", re.I)
ACCORDING_TO = re.compile(r"\baccording to (?:the )?([A-Z][^,;:.]{1,40}?)(?=\s*(?:[,;:.]|$))")
# "4 tankers on fire in Hormuz: Iran state media" and "Coalition: Drone destroyed" credit a party without a verb. Only words that
# name a source count: "Sudan:" and "Middle East war:" are topics.
CREDIT = (r"((?:[\w'’.-]+ ){0,3}(?:media|army|military|navy|forces|ministry|minister|guards?|irgc|police|officials?|sources?|experts?|"
          r"spokes(?:man|woman|person)|government|coalition|ukmto|idf|centcom|un|hospital|rights group|watchdog))")
COLON_CREDIT = (re.compile(r":\s*" + CREDIT + r"\s*$", re.I), re.compile(r"^(?!.*\bnew government\s*:)" + CREDIT + r"\s*:\s+(?=\S+\s+\S)", re.I))
LEADING_VERB = re.compile(r"^" + ATTRIBUTION_VERB + r"$", re.I)
# "Gaza storm claims more lives" and "UK-led Delegation Report Urges" use the verb's letters for something else.
NOT_ATTRIBUTION = re.compile(r"^claims?\s+(?:\S+\s+){0,2}li(?:ves|fe)\b|^report\b|^reports?\s+(?:urges?|finds?|shows?|calls?)\b", re.I)
# "Tanker sinks, multiple casualties reported" reports a toll; nobody is quoted.
CASUALTY_WORDS = re.compile(r"\b(?:casualt\w*|deaths?|dead|killed|injur\w*|wounded|missing|victims?|crew|survivors?)\b", re.I)
SPEAKER_JOINERS = {"of", "the", "and", "al", "el", "for"}
NOT_A_NAME = re.compile(r"(?:he|she|it|they|we|i|his|her|its|their|there|will|no|not|all)\b", re.I)     # "says he has 'no immediate plan'"
UNNAMED_SPEAKERS = {"sources": "Unnamed sources", "source": "An unnamed source", "officials": "Unnamed officials",
                    "diplomats": "Unnamed diplomats", "reports": "Media reports", "report": "A media report",
                    "media": "Media reports"}


# "Kuwait attack: Iraq arrests officials" and "Gaza ceasefire: Israel to withdraw forces" end in a word for a source and name none.
DOES_SOMETHING = {"arrest", "attack", "blast", "stopped", "killed", "wounded", "closed", "reopen", "delegation", "deal", "talks", "threat", "seize", "sanctions", "deny", "price"}


def _names_a_source(text):
    return not (claims.ideas(text)[0] & DOES_SOMETHING or re.search(r"\bto\b", text) or any(re.match(r"[a-z]+[^s'’]s$", w) for w in text.split()[1:-1]))


def _speaker(text):
    text = re.sub(r"\s+", " ", (text or "").strip(" '\"‘’“”"))
    if not text or len(text) > 40 or re.search(r"\d", text) or re.search(r"\b" + ATTRIBUTION_VERB + r"\b", text, re.I) \
            or REACTION.search(text) or CASUALTY_WORDS.search(text) or NOT_A_NAME.match(text):
        return ""
    return UNNAMED_SPEAKERS.get(text.casefold(), text)


def attributed_speaker(title):
    """The party a headline attributes its claim to ("Iran Says 2 Oil Tankers Hit Mines" -> "Iran"), or ""."""
    title = re.sub(r"\s+", " ", title or "").strip()
    if not title:
        return ""
    title = re.sub(r"\s[-–—]\s*(?:media )?reports?\s*$", "", title, flags=re.I)
    credited = re.search(r"(?:^|,\s+)((?:[\w-]+ ){0,2}(?:officials?|sources?|spokesperson)) "
                         r"(?:tells?|told) (?:the )?[A-Z][\w. -]{1,40}$", title)
    if credited and (who := _speaker(credited[1])):
        return who
    for pattern in (TRAILING_SAYS, TRAILING_SPEAKER):
        m = pattern.search(title)
        # A quoted tail ("..., says 'willing to work together'") is the statement, not the speaker.
        if m and not re.match(r"['\"‘’“”]", m.group(1)) and (who := _speaker(m.group(1))):
            return who
    if m := STATEMENT_TAIL.match(title):
        if who := _speaker(m.group(1)):
            return who
    for pattern in COLON_CREDIT:
        if (m := pattern.search(title)) and _names_a_source(m.group(1)) and (who := _speaker(m.group(1))):
            return who
    words = title.split(" ")
    for i, word in enumerate(words[1:7], start=1):
        if LEADING_VERB.match(word.strip(",:")):
            if NOT_ATTRIBUTION.match(" ".join(words[i:])):
                break
            subject = " ".join(words[:i]).rsplit(",", 1)[-1].split()
            # Only a short proper-noun subject is a speaker: "Iran", "Yemen's armed forces", "US military".
            if subject and (all(w[:1].isupper() or w.casefold() in SPEAKER_JOINERS or re.match(r"^[\w.-]+['’]s$", w)
                                for w in subject) or (len(subject) <= 3 and subject[0][:1].isupper())):
                return _speaker(" ".join(subject))
            break
    if m := ACCORDING_TO.search(title):
        return _speaker(m.group(1))
    return ""


# A lead excerpt can name the sole party behind a headline written as fact.
# Only a credit at the start of the account qualifies, not a passing quotation.
ACCOUNT_LEAD = re.compile(
    r"^(?:the )?((?:[\w’'-]+ ){0,3}(?:coalition|government|army|military|navy|police|"
    r"ministry|officials?|sources?|guards?|authorities|spokesperson|civil defen[cs]e))"
    r" (?:says?|said|claim(?:s|ed)?|announced|reported|told|confirmed)\b", re.I)

# A report may credit the UN migration agency by its common name or by
# initials. A mention later in the article is not attribution of the lead.
UN_PREFIX = r"(?:U\.?N\.?|United Nations)(?:['’]s?)? "
IOM_NAME = (rf"(?:the )?(?:{UN_PREFIX}migration agency|(?:{UN_PREFIX})?"
            r"(?:International Organi[sz]ation for Migration(?: \(IOM\))?|IOM))")
IOM_CREDIT = re.compile(
    r"^(?:[A-Z][a-z]+ \d{1,2}, \d{4} \([A-Z .'-]+\) [–—-] )?"
    + IOM_NAME +
    r" (?:says?|said|reports?|reported|estimates?|estimated|announced|confirmed|warns?|warned)\b", re.I)


def account_of(row):
    if re.match(IOM_NAME + r"\s*:", row.get("title", ""), re.I) or IOM_CREDIT.match(row.get("title", "")):
        return "IOM"
    if speaker := attributed_speaker(row.get("title", "")):
        return "IOM" if re.fullmatch(IOM_NAME, speaker, re.I) else speaker
    intro = re.sub(r"^\[?[A-Z][\w, ]{1,32} (?:--|[—–])\s*", "", (row.get("summary") or "").strip())
    if IOM_CREDIT.match(intro):
        return "IOM"
    credited = ACCOUNT_LEAD.match(intro)
    if credited:
        return _speaker(credited[1])
    named = re.match(r"^(?:The )?([A-Z][\w’'-]+(?: [A-Z][\w’'-]+){0,3}) (?:says?|said|alleges?|denies)\b", intro)
    return _speaker(named[1]) if named else ""


def mark_provenance(members, carrying):
    """Pick one auditable representative per supporting family, retaining all reports."""
    eligible = sorted((r for r in carrying if independent_report(r)), key=grade_rank)
    support = independent_reports(eligible)
    # A curated source document counts once within a claim. Never join different
    # events simply because the same document covers them both.
    if len(support) > 1:
        records = news_index.curated_records()
        seen_records = set()
        for name, row in list(support.items()):
            record = records.get(news_index.canonical(row.get("url")))
            if record:
                if record["url"] in seen_records:
                    del support[name]
                seen_records.add(record["url"])
    if members and members[0].get("bulletinKey"):
        named = next((r for r in eligible if r.get("bulletinCredit") == "JMIC"), None)
        support = {"JMIC": named} if named else {}
    names = {id(row): name for name, row in support.items()}
    for row in members:
        row.pop("evidenceFamily", None)
        row.pop("evidenceRole", None)
        if row.get("claimRole"):
            continue
        if id(row) in names:
            row["evidenceRole"] = "counted"
            row["evidenceFamily"] = names[id(row)]
        elif news_index.direct_official(row):
            row["evidenceRole"] = "official"
        elif secondary_report(row):
            row["evidenceRole"] = "secondary"
        elif independent_report(row):
            row["evidenceRole"] = "shared"
        else:
            row["evidenceRole"] = "excluded"
    return support


def unsupported_counts(lead, carrying):
    """Other coverage of an incident may establish only part of a compound headline."""
    missing = []
    for unit, amount in news_index.stated_counts(lead.get("title", "")).items():
        matching = [r for r in carrying if independent_report(r) and
                    news_index.stated_counts(r.get("title", "")).get(unit) == amount]
        if len(independent_sources(matching)) < 2:
            missing.append(unit)
    return missing


def evidence_of(members, lead, newsrooms):
    """Plain-language evidence for readers, from the reports that carry the lead's claim: Confirmed (two or more independent newsrooms including a reliable
    non-partisan one, or an official source), Attributed (the lead reports what a named party says, so only the
    statement is established), Claimed (the lead is a claim, or only partisan or state media carry it) or Reported.
    "confirmers" names who stands behind the status; "outlets" and "origins" keep the coverage counts apart: many
    outlets can carry one newsroom's report, and only identified reporting origins count as independent.
    The A-F grades stay internal; they still decide leads and theatre levels."""
    gn = " (via Google News)"
    credible = [m for m in members if m.get("label") not in {"partisan", "state"} and not is_secondary_aggregator(m)]
    official = any(news_index.direct_official(m) for m in members)
    reliable = any(str(m.get("grade") or "")[:1] in {"A", "B"} for m in credible
                   if news_index.confirmation_eligible(m))
    speaker = "" if official else account_of(lead)
    def newsroom(row):
        name = (row.get("source") or "").replace(gn, "")
        return row.get("reportingOrigin") or reporting_origin(row.get("source") or "", row.get("summary", "")) or name

    if not credible or CLAIM.search(lead.get("title", "")):
        status = "claimed"
    elif re.search(r"\b(?:reportedly|purportedly|allegedly|unconfirmed|suspected|possible)\b", lead.get("title", ""), re.I) \
            or (mine_claim(lead.get("title", "")) and not official and not speaker):
        # Newsrooms repeating that a mine hit a ship repeat one side: Iran says so and shipping bodies dispute it.
        status = "reported"
    elif speaker and (newsrooms >= 2 or len(members) >= 2 and any(secondary_report(r) for r in members)):
        status = "attributed"
    elif official or (newsrooms >= 2 and len(credible) >= 2 and reliable):
        status = "attributed" if speaker else "confirmed"
    else:
        status = "reported"

    confirmers = []
    pool = [m for m in members if news_index.direct_official(m)] if official else (credible or members)
    for row in sorted(pool, key=lambda m: (grade_rank(m), str(m.get("t") or ""))):
        name = newsroom(row)
        if name and name not in confirmers:
            confirmers.append(name)
    outlets = len({(m.get("source") or "").replace(gn, "") for m in members} - {""})
    origins = len({m.get("reportingOrigin") or reporting_origin(m.get("source") or "", m.get("summary", ""))
                   for m in members if m.get("label") != "official"} - {""})
    evidence = {"status": status, "newsrooms": newsrooms, "partisanOnly": not credible, "official": official,
                "confirmers": confirmers[:2], "outlets": outlets, "origins": origins}
    if speaker:
        evidence["speaker"] = speaker
    return evidence


MAX_ENTITIES = 8
_GAZ_CACHE = {}


class Gazetteer:
    """Compiled lookup over scripts/gazetteer.json. Short all-caps terms (UAE, IRGC, US) match case-sensitively,
    every other term is case-insensitive. A term maps to a country (ISO2) or to an entity (which can imply countries)."""

    def __init__(self, data):
        self.countries = {cc: v.get("name", cc) for cc, v in (data.get("countries") or {}).items()}
        self.entities = {e["name"]: e for e in (data.get("entities") or [])}
        ci, cs = {}, {}

        def add(term, kind, key):
            term = (term or "").strip()
            if not term:
                return
            exact = term.isupper() and len(term) <= 4 or term in {"US", "U.S.", "U.K.", "UK"}
            table = cs if exact else ci
            table.setdefault(term if exact else term.casefold(), (kind, key))

        for name, ent in self.entities.items():
            for t in [name] + list(ent.get("aliases") or []):
                add(t, "e", name)
        for cc, v in (data.get("countries") or {}).items():
            for t in v.get("terms") or []:
                add(t, "c", cc)
            add(v.get("name"), "c", cc)
        self.ci, self.cs = ci, cs
        self.ci_rx = self._compile(ci.keys(), flags=re.I, plural=True)
        self.cs_rx = self._compile(cs.keys(), flags=0, plural=False)

    @staticmethod
    def _compile(terms, flags, plural):
        terms = sorted({t for t in terms if t}, key=lambda t: (-len(t), t))
        if not terms:
            return None
        parts = []
        for t in terms:
            p = re.escape(t).replace(r"\ ", r"\s+")
            if plural and len(t) >= 5 and t[-1].isalpha() and t[-1].lower() != "s":
                p += "s?"
            parts.append(p)
        return re.compile(r"(?<![\w])(?:" + "|".join(parts) + r")(?![\w])", flags)

    def scan(self, text):
        """Return [(position, kind, key)] for every gazetteer hit in text, in reading order."""
        hits = []
        if not text:
            return hits
        if self.ci_rx:
            for m in self.ci_rx.finditer(text):
                k = m.group(0).casefold()
                k = re.sub(r"\s+", " ", k)
                hit = self.ci.get(k) or (self.ci.get(k[:-1]) if k.endswith("s") else None)
                if hit:
                    hits.append((m.start(), hit[0], hit[1]))
        if self.cs_rx:
            for m in self.cs_rx.finditer(text):
                hit = self.cs.get(m.group(0))
                if hit:
                    hits.append((m.start(), hit[0], hit[1]))
        hits.sort()
        return hits


def load_gazetteer(path=None):
    """Load the gazetteer once. A missing or corrupt file degrades to no tagging, never to a failed run."""
    path = path or GAZETTEER_PATH
    if path in _GAZ_CACHE:
        return _GAZ_CACHE[path]
    try:
        with open(path, encoding="utf8") as f:
            g = Gazetteer(json.load(f))
    except (OSError, ValueError, KeyError, TypeError, re.error) as e:
        print("gazetteer unavailable:", repr(e)[:100], file=sys.stderr)
        g = None
    _GAZ_CACHE[path] = g
    return g


def _strip_dateline(text):
    """Remove leading wire datelines ('KUWAIT CITY, Dec 22:', 'DUBAI, Dec 22 (Reuters) -') before geo tagging."""
    if not text:
        return ""
    # Only strip when the prefix looks like an uppercase city or explicitly includes a month+day / agency.
    m = re.match(
        r"^\s*(?:[A-Z][A-Z\s.'-]{2,28}(?:,\s*[A-Z][a-z]{2,9}\s+\d{1,2})?(?:\s*\([^)]{2,25}\))?\s*[:–—-]+\s*|"
        r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2},\s*[A-Z][a-z]{2,9}\s+\d{1,2}(?:\s*\([^)]{2,25}\))?\s*[:–—-]+\s*|"
        r"\((?:Reuters|AP|AFP|WAM|KUNA|SPA|QNA|BNA|ONA)\)\s*[:–—-]*\s*)+",
        text,
    )
    return text[m.end():] if m else text


def tag_geo(title, summary="", gaz=None):
    """Countries (ISO2) and entities named in a headline and summary. Title mentions rank first."""
    gaz = gaz or load_gazetteer()
    if gaz is None:
        return [], []
    score, order = {}, 0
    ents = {}
    clean_sum = _strip_dateline(summary or "")
    for text, w in ((title or "", 0), (clean_sum, 1)):
        for pos, kind, key in gaz.scan(text):
            order += 1
            if kind == "c":
                score.setdefault(key, (w, order))
            else:
                ents.setdefault(key, (w, order))
                for cc in gaz.entities[key].get("countries") or []:
                    score.setdefault(cc, (w, order))
    countries = [k for k, _ in sorted(score.items(), key=lambda kv: kv[1])][:MAX_COUNTRIES]
    entities = [k for k, _ in sorted(ents.items(), key=lambda kv: kv[1])][:MAX_ENTITIES]
    return countries, entities


# Severity 1-5 from a rule table over the headline (and the summary only for casualty counts).
#  5 mass-casualty or regime-level event, 4 strike on shipping or energy or infrastructure, 3 kinetic action,
#  casualties, sanctions action or closure, 2 diplomacy and market news, 1 routine.
KINETIC = r"(?:strike[sd]?|struck|attack(?:s|ed|ing)?|missiles?|drones?|bomb(?:s|ed|ing)?|shell(?:s|ed|ing)|raid(?:s|ed)?|airstrikes?|rockets?|intercept(?:s|ed)?|ambush|clash(?:es|ed)?|explosions?|blasts?|torpedo\w*|hit)"
TARGET = r"(?:tankers?|vessels?|ships?|freighters?|refiner(?:y|ies)|ports?|terminals?|pipelines?|airports?|bases?|embass(?:y|ies)|oil(?!\s+(?:prices?|demand|output|supply|revenue|income|markets?|exports?|shares|stocks|majors?|futures))|LNG|gas(?!\s+(?:prices?|demand|markets?))|facilit(?:y|ies)|plants?|fields?|infrastructure|power station|desalination|hospitals?|convoys?|oilfields?|rig)"
SEVERITY_RULES = [
    (5, re.compile(r"\b(?:declares? war|declaration of war|nuclear (?:strike|weapon|test|detonat\w*)|mass[- ]casualt\w*|massacre|full[- ]scale (?:war|invasion|offensive)|invasion|coup|assassinat\w*|ceasefire (?:collapse[sd]?|breaks? down|shatter\w*)|collapse of (?:the )?(?:ceasefire|truce)|(?:strait of )?hormuz (?:closed|closure|shut)|closes? (?:the )?strait|shut(?:s|ting)? (?:the )?strait)\b", re.I)),
    (4, re.compile(r"\b" + KINETIC + r"\b.{0,70}\b" + TARGET + r"\b|\b" + TARGET + r"\b.{0,60}\b(?:struck|hit|attacked|targeted|ablaze|on fire|sunk|sinks?|explod\w*)\b|\b(?:naval|sea|limpet) mines?\b|\b(?:hit|hits|hitting|struck|strikes?|striking)\s+(?:a\s+|\w+\s+)?mines?\b|\bmines?\b.{0,30}\b(?:strait|gulf|red sea|hormuz|waters|shipping lane)\b|\b(?:tankers?|vessels?|ships?|freighters?)\b.{0,40}\b(?:under fire|came under|fired (?:on|at|upon)|shot at|gunfire)\b|\b(?:seiz(?:e|es|ed|ure|ing)|hijack\w*|boarded|detained) (?:a |an |the )?(?:\w+ ){0,2}(?:tankers?|vessels?|ships?)|\b(?:closure|closes|closed|shut|shuts|halts?|halted|suspends?|suspended)\b.{0,40}\b(?:airspace|strait|canal|port|ports|terminal|pipeline|border|crossing|embassy)\b|\b(?:ceasefire|truce) (?:violat\w*|broken|breach\w*)|\bblockad\w+|\bstate of emergency\b|\bmartial law\b|\bsovereign default\b|\bdefaults? on\b|\bdevalu\w+|\bUKMTO\b.{0,60}\b(?:incident|reports?|advis\w+)\b|\bexecut(?:es|ed|ion)\b|\bdowned? (?:a |an )?(?:drone|aircraft|jet|plane|helicopter)\b|\bnuclear (?:site|facilit\w+|enrichment|programme|program)\b.{0,40}\b(?:strike|attack|hit)\b", re.I)),
    (3, re.compile(r"\b" + KINETIC + r"\b|\b(?:killed|kills|dead|death toll|casualt\w*|wounded|injured|hostages?|abduct\w*|kidnap\w*|massacr\w*)\b|\b(?:sanctions?|sanctioned|(?<!status )designat(?:es|ed|ion|ions)|blacklist\w*|asset freeze|OFAC|OFSI)\b|\b(?:closed|closes|closure|shut|shuts|halted|halts|suspended|suspends|suspension|embargo|ban(?:s|ned)?)\b|\b(?:arrests?|arrested|detain\w*|crackdown|protests?|protesters|unrest|riots?|strikes? (?:by|of) workers)\b|\b(?:cuts?|raises?|hikes?|holds?|slashes?) (?:key |benchmark |policy )?(?:interest )?rates?\b|\b(?:downgrad\w+|upgrad\w+|credit rating)\b|\b(?:escalat\w+|threatens?|warns? of|retaliat\w*|incursion|offensive|evacuat\w+|mobili[sz]\w+)\b|\b(?:House|Senate|Congress|Knesset|Majlis|parliament)\b.{0,25}\b(?:votes?|voted|passes|passed|approves?|approved|rejects?|rejected)\b|\bwar powers\b", re.I)),
    (2, re.compile(r"\b(?:shortages?|rationing|blackouts?|power cuts|talks|ceasefire|truce|summit|negotiat\w*|envoy|mediat\w*|diplomat\w*|minister\w*|agreement|deal|accord|treaty|visit|meets?|meeting|election\w*|parliament|budget|oil prices?|crude|Brent|OPEC\+?|IMF|sukuk|IPO|stocks?|bonds?|GDP|inflation|investment|trade|tariffs?|exports?|imports?|output|production|quota|loan|funding|aid)\b", re.I)),
]
CASUALTY_COUNT = re.compile(r"\b(?:killed|kills?|dead|dies|deaths?|martyred|slain)\s+(?:at least |over |more than |nearly |about |around |some )?(\d[\d,]*)\b|\b(\d[\d,]*)\s+(?:\w+\s+){0,2}(?:killed|dead|die|dies|died|dying|martyred|slain)\b|\btoll\b\W+(?:\w+\s+){0,3}?(\d[\d,]*)", re.I)
# Central bank decisions are named in many ways: "hikes base rate", "raises repo and reverse repo rates", "25 bps hike".
RATE_MOVE = re.compile(r"\b(?:cuts?|raises?|hikes?|holds?|keeps?|slashes?|lowers?|leaves?)\b.{0,30}\b(?:base|repo|policy|key|benchmark|interest|lending|deposit|overnight)(?: and reverse repo)? rates?\b|\b\d+\s*(?:bps|basis[- ]points?) (?:hike|cut|rise|increase|reduction)\b", re.I)
# A government's statement about an event elsewhere is not the event. "UAE condemns assassination attempt" stays low.
STATEMENT_ONLY = re.compile(r"\b(?:condemns?|condemned|denounces?|deplores?|welcomes?|welcomed|congratulates?|hails?|praises?|offers? condolences|expresses? (?:solidarity|condolences|concern|support))\b", re.I)
ANALYSIS_TITLE = re.compile(r"^(?:opinion|analysis|explainer|editorial|commentary|podcast|review|why|how|what|will|can|should|is|are|the (?:case|real|future|myth))\b|\?\s*$", re.I)


def last_step(members, headline=""):
    """The report that last moved the event on (key_events.py). `members` is in time order. The first report always counts."""
    return members[key_events.developments(members, headline)[-1][0]]


def new_fact_at(members, headline=""):
    return last_step(members, headline)["t"]


NOTICE_HOURS = 12
NOTICE_PLACE = re.compile(r"UKMTO #?[\d-]+ · Attack · .*?\b(Hormuz|Red Sea|Gulf of Oman|Gulf of Aden|Bab el-Mandeb)\b", re.I)


def struck_again(step, members, notices):
    """A second ship hit in the same waters is told in the words of the first ("Tanker hit by projectile in Strait of Hormuz, UKMTO
    says"). A UKMTO notice of an attack there, issued since the story last moved, dates it: the first report on UKMTO's word filed
    after the notice is then the story's last new fact. A late repeat or a reaction that does not name UKMTO moves nothing."""
    for notice in sorted(notices, key=lambda n: n["_ts"], reverse=True):
        place = NOTICE_PLACE.match(notice.get("title", ""))
        if not place or notice["_ts"] <= step["_ts"]:
            continue
        told = [m for m in members if timedelta(0) <= m["_ts"] - notice["_ts"] <= timedelta(hours=NOTICE_HOURS)
                and MARITIME_OFFICE.search(m.get("title", "")) and is_incident(m.get("title", "")) and place[1].lower() in m.get("title", "").lower()]
        if told:
            return min(told, key=lambda m: m["_ts"])
    return step


# Spelled-out tolls ("Thirteen people die", "dozens killed") count like figures.
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
                "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
                "dozens": 24, "dozen": 12, "scores": 40, "hundreds": 200}
WORD_TOLL = re.compile(r"\b(" + "|".join(WORD_NUMBERS) + r")\s+(?:\w+\s+){0,2}(?:killed|dead|die|dies|died|dying|martyred|slain)\b", re.I)
LIVES_LOST = re.compile(r"\b(?:claims?|claimed|costs?|cost)\s+(?:a |an |the )?(?:\w+(?:'s|’s)?\s+){0,2}(?:life|lives)\b", re.I)


def casualty_count(text):
    best = 0
    for m in WORD_TOLL.finditer(text or ""):
        best = max(best, WORD_NUMBERS[m.group(1).lower()])
    if LIVES_LOST.search(text or ""):
        best = max(best, 1)
    for m in CASUALTY_COUNT.finditer(text or ""):
        raw = m.group(1) or m.group(2) or m.group(3) or ""
        # A number that is an age or part of a list of ages ("aged 35, 25 and 19 were killed") is not a toll.
        if m.group(2) and re.search(r"(?:\bages?d?\b|\band|,)\s*$", (text or "")[max(0, m.start(2) - 14):m.start(2)], re.I):
            continue
        try:
            best = max(best, int(raw.replace(",", "")))
        except ValueError:
            pass
    return best


# Severity reads the main clause. A trailing "despite ..." or "amid ..." clause is background, not the event:
# "US ends legal status for Lebanese nationals despite Israeli invasion" is not an invasion story.
SUBORDINATE = re.compile(r"\s*,?\s+(?:despite|amid|amidst|in the wake of|even as|while)\s+.*$", re.I)
# A denial, warning, vow or appeal is a reaction to an event, not the event. It is capped at 2 when the reaction verb
# comes before any act, unless the headline also reports a completed act ("... day after hitting a tower").
REACTION = re.compile(
    r"\b(?:den(?:y|ies|ied)|rejects?|dismiss(?:es|ed)?|refutes?|vows?|vowed|pledges?|promises?|promised|swears?|swore|"
    r"warns?|warned|threatens?|threatened|urges?|calls? (?:for|on)|demands?)\b", re.I)
COMPLETED_ACT = re.compile(
    r"\b(?:after|following)\s+(?:\w+\s+){0,3}(?:hitting|striking|attacking|attacks?|strikes?|bombing|shelling|downing|killing)\b", re.I)
CLAIM = re.compile(r"\b(?:claims?|claimed|alleges?|alleged|purportedly|accus(?:es|ed|ing|e)|accusations?)\b", re.I)
# Deaths from an accident, a disaster or a disease are a humanitarian story, not a security event, and stay at 3 or below.
DISASTER = re.compile(r"\b(?:crash(?:es|ed)?|poisoning|floods?|flooding|earthquake|quake|landslide|storm|fire breaks out|blaze|collapse[sd]?|drown\w*|stampede|road accident|traffic accident|outbreak|cholera|epidemic|heatwave)\b", re.I)
# "Exports hit eight-month high" and "output hits 3.3m bpd" are statistics, not strikes. A bare number is not enough:
# "jets hit 40 positions".
RECORD_HIT = re.compile(
    r"\b(?:hits?|hitting) (?:an? |its |their |the )?(?:(?:[\w-]+ ){0,2}(?:highs?|lows?|peak|record|milestone)\b"
    r"|(?:[$€£]|(?:AED|SAR|QAR|USD|Dh|Rs) ?)?\d[\d.,]*(?: ?(?:%|percent\b|per cent\b|bpd\b|barrels\b|(?:bn|billion|mn|million|m|tn|trillion)\b))+"
    r"(?! (?:\w+ )?(?:terminal|refinery|plant|facility|port|project|tanker|ship|base|site))"
    r"|[$€£]\d[\d.,]*(?= (?:a|per|as|on|in|amid|after|for|by)\b|[,;:]|$))", re.I)
RETROSPECTIVE = re.compile(r"\b(?:grill\w*|hearing|inquiry|probe into|review into|anniversary|lawsuit|sues|sued|trial|sentenced|jailed|years? (?:in prison|for)|(?:took|carried|handled|earned|lost|gained|grew|rose|fell)\b.{0,40}\bin 20\d\d as)\b", re.I)   # "... took the traffic in 2026 as Hormuz closed" looks back on the year
# Investigations of past events, revenue and cost tallies, corporate deals and opinion quotes are context, not events.
INVESTIGATION = re.compile(r"\b(?:finds traces|investigation (?:finds|reveals)|traces of|evidence of)\b", re.I)
TALLY = re.compile(r"\b(?:cost|deprived|cut off|halted|lost)\b.{0,40}\b(?:revenue|sales|income|exports?)\b", re.I)
CORPORATE = re.compile(r"\b(?:sells?|sold|buys?|acquires?|acquisition|stake in|merger|IPO|listing|to manage|closes? (?:on |at )?(?:USD|US\$|\$|AED|SAR|QAR)\s?\d|\w+ fund\b)", re.I)
OPINION = re.compile(r"\b(?:must|should|needs? to) be\b.{0,80}\bsays\b|\bsays\b.{0,80}\b(?:must|should) be\b", re.I)
# Smuggling of goods is law enforcement; smuggling of weapons is a security story.
GOODS_SMUGGLING = re.compile(r"\bsmuggl\w*", re.I)
ARMS_SALE = re.compile(r"\b(?:approves?|approved|clears?|cleared|signs?|signed)\b.{0,60}\b(?:sales?|package|deal|contract)\b", re.I)
ARMS = re.compile(r"\b(?:weapons?|arms|missiles?|drones?|rockets?|explosives?|ammunition)\b", re.I)
# An attack on Gulf territory, waters or energy assets is the core risk for this site's readers.
GULF_TARGET = re.compile(
    r"\b(?:Saudi\w*|Riyadh|Jeddah|Jazan|Jizan|Yanbu|Abqaiq|Ras Tanura|Dhahran|UAE|Emirat\w*|Abu Dhabi|Dubai|Fujairah|Ruwais|"
    r"Qatar\w*|Doha|Ras Laffan|Kuwait\w*|Bahrain\w*|Manama|Oman\w*|Muscat|Duqm|Aramco|ADNOC|GCC|Gulf (?:states|shipping|waters))\b", re.I)


# Danger told without a strike word: the defences firing, things falling, people told to take cover or leave.
_FIRE = (r"(?:engag(?:es?|ed|ing)|downs?|downed|downing|shoots?|shot|repels?|repelled|repelling|responds?|responded|responding|destroys?|destroyed|"
         r"confronts?|confronted|confronting|thwarts?|thwarted|deals with|dealt with|dealing with|activated|fires?|fired|firing|in action)")
DEFENCE_ACT = re.compile(
    r"\bair defen[cs]es?(?: (?:systems?|forces?|units?|batter(?:y|ies)))? (?:(?:is|are|were|was|again|have|has) )?" + _FIRE + r"\b"
    r"|\bair defen[cs]es deal with\b|\b(?:activat(?:es|ed)|fires?|fired)\b.{0,12}\bair defen[cs]es?\b"
    r"|\b" + _FIRE + r"\b.{0,30}\b(?:uavs?|unmanned aircraft|projectiles?|hostile (?:aerial |air )?(?:targets?|objects?|aircraft))\b"
    r"|\b(?:projectiles?|shrapnel|debris|uavs?)\b.{0,30}\b(?:lands?|landed|falls?|fell|falling|crash(?:es|ed)?|rains?|hits?|injur\w*|damag\w*)\b"
    r"|\bairspace\b.{0,25}\b(?:closed|shut|shuts|closes|closure)\b", re.I)
SIREN = re.compile(
    r"\bsirens?\b.{0,25}\b(?:sounds?|sounded|sounding|heard|wail\w*|blar\w*|activated|triggered|go(?:es)? off|went off)\b|\b(?:sound|activat|trigger)\w*\b.{0,20}\bsirens?\b"
    r"|\b(?:booms?|bangs)\b.{0,12}\b(?:heard|rocks?|shakes?)\b", re.I)
TAKE_COVER = re.compile(
    r"\bshelter(?:ing)? in place\b|\b(?:take|seek) (?:shelter|cover)\b|\b(?:stay|remain) (?:indoors|inside|at home)\b|\bnearest (?:safe place|shelter|bomb shelter)\b"
    r"|\bleave (?:immediately|now)\b|\b(?:advis\w+|warns?|warned) (?:\w+ ){0,2}against (?:all |all but essential |non-essential |any )?travel\b|\bdo not travel\b|\bforce majeure\b", re.I)
# Told to leave: only people at risk. "MPs call on US forces to leave" is politics.
LEAVE = re.compile(
    r"\b(?:urg|tell|told|order|advis|warn|call|ask)\w*\b.{0,30}\b(?:citizens?|nationals?|residents?|americans?|britons?|expats?|expatriates|civilians?|people|public|families|staff|workers|"
    r"passengers|travell?ers|tourists?|visitors|villagers?|inhabitants|households)\b.{0,30}\bto (?:leave|depart|evacuate|get out)\b", re.I)
# In the same clause, these say it is not happening: a denial, an end, an exercise, a ceremony, a plan, a visa case or a sale.
NOT_NOW = re.compile(
    r"\b(?:den(?:y|ies|ied)|not closed|no sirens?|no force majeure|(?:falls?|rises?|drops?|gains?) \d[\d.]*(?=%| per ?cent)|construction|(?:1[89]|20[01])\d\d|no truth|untrue|rumou?rs?|false alarm|by mistake|no longer|ended|ends|lift(?:s|ed|ing)?|eas(?:es|ed|ing)|reopen\w*|resum\w*|cancel\w*|"
    r"drills?|exercises?|simulat\w*|rehears\w*|tests?|tested|testing|(?:to|will) sound|monthly|annual|scheduled|memorial|remembrance|commemorat\w*|anniversary|"
    r"visas?|overstay\w*|contracts?|makers?|manufacturers?|investors?|stocks|rocket launch|space debris|asteroid|meteor\w*)\b", re.I)
# Nature and accidents send people indoors too, wherever the headline says so.
NATURAL = re.compile(
    r"\b(?:weather|storms?|rain|rains|rainfall|floods?|flooding|wildfires?|quake|earthquake|tsunami|gas leak|chemical leak|fog|dust|sandstorms?|heat|heatwave|cyclone|snow|temperatures?|covid\S*|flu|virus)\b", re.I)
CLAUSE = re.compile(r"[;:,.]\s+|\s+(?:as|while|after|(?<!all )but|when|before)\s+", re.I)


def alarm_level(text):
    """3 when people are told to take cover or leave, 4 when defences fire or something falls on the Gulf. Each clause speaks for
    itself, so "flights resume elsewhere" does not silence the sirens in the clause before it."""
    level, natural = 1, NATURAL.search(text)
    for clause in CLAUSE.split(text):
        if NOT_NOW.search(clause):
            continue
        if DEFENCE_ACT.search(clause):
            level = max(level, 4 if GULF_TARGET.search(text) else 3)
        elif SIREN.search(clause) or not natural and (TAKE_COVER.search(clause) or LEAVE.search(clause)):
            level = max(level, 3)
    return level


AS_CLAUSE = re.compile(
    r"\s*,?\s+as\s+(?!well as\b|many as\b|much as\b|part of\b|of\b|soon as\b|long as\b|far as\b|a result\b|expected\b|planned\b)"
    r"(?=(?:\S+\s+){2,}\S).*$", re.I)


def rule_level(text):
    for lv, rx in SEVERITY_RULES:
        if rx.search(text):
            return lv
    return 1


# The attack explains the visit. Do not score a hospital courtesy call as fresh casualties.
VISIT = re.compile(r"\b(?:governor|emir|minister|president|king|prince|officials?)\b.{0,34}\bvisits?\s+"
                   r"(?:hospitals?\b|(?:the |those |people |patients? )?(?:injured|wounded|victims?)\b)", re.I)
NEW_HARM = re.compile(r"\b(?:death toll|rises? to|dies?|died|succumb\w*|fresh|new|another|second|evacu\w*|"
                      r"kills?|killed|killing|dead|fatal\w*|as|while|amid|following|after|during|and)\b|[,;]|\d", re.I)


def casualty_visit(title):
    visit = VISIT.search(title)
    if not visit or NEW_HARM.search(title) or re.search(r"\b" + KINETIC + r"\b", title[:visit.start()], re.I):
        return False
    # Require the attack to be background to the visit, not a new attack at the hospital.
    return bool(re.search(r"\b(?:injured|wounded|victims?) (?:in|of|by|from) (?:[\w’-]+ ){0,5}(?:attack|strike|blast|bombing)s?[.!]?$",
                          title, re.I))


# Harm the headline only refers to. Each pattern takes out its own words and leaves the rest to be scored, so a real event in
# the same headline still counts: "January massacre victims", "Israel's history of killings", oil moving on "strike risk".
_MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
PAST_HARM = re.compile(
    r"\b(?:" + _MONTH + r"(?:,? (?:19|20)\d\d)?|(?:19|20)\d\d|last (?:year|month)(?:'s|’s)?) (?:massacre|assassination) (?:victims?|survivors?|families|memorials?|anniversary)\b", re.I)
HISTORY_OF = re.compile(r"(?:'s|’s) (?:long )?history of (?:\w+ ){0,2}(?:massacres|assassinations|killings|bombings|attacks|strikes)\b", re.I)
FEARED_HARM = re.compile(
    r"\b(?:strike|attack|war) risk\b|\b(?:strikes?|attacks?|war) (?:fears|jitters)\b"
    r"|\b(?:fears?|risks?) of (?:(?!(?:after|as|following|nuclear)\b)[\w’'-]+ ){0,3}(?:strikes?|attacks?|war)\b", re.I)
MARKET_MOVE = re.compile(r"\b(?:oil|crude|brent|stocks?|shares|markets?|prices?|yields?|bonds?|gold|copper)\b", re.I)
# "We have not identified preparations to attack": that attack is not the news. The phrase never crosses into another clause.
NOT_COMING = re.compile(
    r"\b(?:no|not|without)\b (?:[\w’'-]+ ){0,3}(?:preparations?|plans?|signs?|intentions?|indications?) (?:to|of|for) (?:(?!(?:after|as|following|since|from)\b)[\w’'-]+ ){0,2}(?:attacks?|strikes?|invade|war)\b", re.I)
# A year's count of murders is crime, however high it runs.
CRIME_TOLL = re.compile(r"\b(?:homicide|murder) (?:toll|tally|count|rate)\b.{0,30}\bthis year\b", re.I)


def severity_of(title, summary="", theatre="", label="", gr=""):
    """Rule-table severity 1-5 by consequence. The headline's main clause sets the level. Reactions (denials, vows,
    warnings) are capped at 2, explicit CLAIM wording without casualties at 3, goods smuggling at 2,
    retrospective pieces at 3, and
    commentary and think-tank pieces at 2. A strike on Gulf territory or Gulf energy assets is at least 4."""
    full = title or ""
    if sports_feature(full):
        return 1
    if judicial_followup(full) or casualty_visit(full):
        return 2
    # A pitch invasion is not a military invasion. Keep other harm in the same headline.
    full = PITCH_INCIDENT.sub("sports incident", full)
    full = RECORD_HIT.sub("reach a record", full)
    if CRIME_TOLL.search(full) and not re.search(r"\bmassacre\b|\bgunmen\b|\bkill(?:s|ed)? \d|\b" + KINETIC + r"\b", full, re.I):
        return 2
    past = HISTORY_OF.search(full)
    full = PAST_HARM.sub("past event", full)
    if MARKET_MOVE.search(full):
        full = FEARED_HARM.sub("worry", full)
    full = NOT_COMING.sub("no such plan", full)
    past = past and not re.search(r"\b" + KINETIC + r"\b", HISTORY_OF.sub("", full), re.I)
    text = SUBORDINATE.sub("", full) or full
    # "Stocks decline as lower oil prices hit energy shares": an "as" clause is background when the main clause is an
    # event of its own. A main clause that matches no rule ("Eisenkot replaces Netanyahu as Israel PM") keeps it all.
    main = AS_CLAUSE.sub("", text)
    if main != text and len(main.split()) >= 3 and rule_level(main) >= 2:
        text = main
    level = rule_level(text)
    if re.search(r"\b(?:forces|troops|army|military) (?:have |has )?invade[ds]? ", text, re.I) and not re.search(
            r"\b(?:if|could|would|might|fear\w*|exercise|drill|simulation|scenario|what if)\b", text, re.I):
        level = 5
    n = casualty_count(text) or casualty_count(summary)
    if n >= 50:
        level = max(level, 5)
    elif n >= 10:
        level = max(level, 4)
    elif n >= 1:
        level = max(level, 3)
    if RATE_MOVE.search(text):
        level = max(level, 3)
    kinetic = re.search(r"\b" + KINETIC + r"\b", text, re.I)
    if kinetic and GULF_TARGET.search(text):
        level = max(level, 4)
    reaction = REACTION.search(text)
    if reaction and (not kinetic or reaction.start() < kinetic.start()) and not COMPLETED_ACT.search(text) \
            and not casualty_count(text):
        level = min(level, 2)
    if re.search(r"\b(?:suspected|possible|unconfirmed|alleged|reported)\s+(?:targeted\s+)?(?:assassination|invasion|coup)\b", text, re.I) and n < 50:
        level = min(level, 4)
    if CLAIM.search(text) and not casualty_count(text):
        level = min(level, 3)
    if retrospective_feature(full):
        level = min(level, 2)
    if past or RETROSPECTIVE.search(text):
        level = min(level, 3)
    if (INVESTIGATION.search(text) or TALLY.search(text)) and not casualty_count(text):
        level = min(level, 3)
    if (CORPORATE.search(text) or OPINION.search(text)) and not casualty_count(text):
        level = min(level, 2)
    if road_incident(full) or civil_disaster(full):
        level = min(level, 2)
    elif DISASTER.search(text) and not kinetic:
        level = min(level, 3)
    if ARMS_SALE.search(text) and not casualty_count(text):
        level = min(level, 3)
    if GOODS_SMUGGLING.search(text) and not ARMS.search(text):
        level = min(level, 2)
    if not retrospective_feature(full) and not RETROSPECTIVE.search(text):   # an embassy that "urges" its citizens to leave is no mere reaction
        level = max(level, alarm_level(text))
    if label == "analysis" or ANALYSIS_TITLE.search(text) or (STATEMENT_ONLY.search(text) and not casualty_count(text)):
        level = min(level, 2)
    return max(1, min(5, level))


WIRE_AGENCIES = {"Reuters", "AP News", "Associated Press", "AFP", "Bloomberg", "Dow Jones"}


def source_type(item):
    """wire, official, regional, partisan, analysis, aggregator, or global (large international outlets)."""
    src = norm_src((item.get("source") or "").replace(" (via Google News)", ""))
    label = item.get("label") or ""
    if label == "official" or src in OFFICIAL:
        return "official"
    if label in ("partisan", "state") or src in PARTISAN or src in STATE:
        return "partisan"
    if label == "analysis":
        return "analysis"
    if src in WIRE_AGENCIES or item.get("reportingOrigin") in WIRE_AGENCIES:
        return "wire"
    if (item.get("source") or "").endswith(" (via Google News)") or label == "aggregator":
        return "aggregator"
    if label == "global":
        return "global"
    return "regional"


GENERIC_TOKENS = frozenset("""iran iranian israel israeli saudi gulf middle east yemen syria lebanon iraq egypt sudan libya turkey
oil gas war says said""".split())


INCIDENT_COMMON = frozenset("""
gaza palestinian houthi yemeni arabia army force military killed kill dead death strike
airstrike air attack hit struck missile wounded injure injured people official media
""".split())


# A stronger, conflicting detail beats a shared country or recurring actor.
INCIDENT_FACETS = (
    ({"mine"}, {"projectile"}, {"collision"}, {"grounding"}),
    ({"prison", "prisoner", "detention"}, {"coastguard", "guard"}, {"hospital"},
     {"school"}, {"university"}, {"refinery"}, {"airport"}, {"embassy"}),
    ({"baby", "newborn", "womb", "infant"}, {"player", "athlete"}, {"journalist", "reporter"},
     {"paramedic", "medic"}, {"teacher"}, {"diplomat"}),
)


INCIDENT_TERMS = frozenset().union(*(g for facet in INCIDENT_FACETS for g in facet))


def compatible_incidents(left, right):
    if INCIDENT_TERMS.isdisjoint(left) or INCIDENT_TERMS.isdisjoint(right):
        return True
    for facet in INCIDENT_FACETS:
        a = {i for i, group in enumerate(facet) if group & left}
        if a and any(group & right for group in facet) and not any(facet[i] & right for i in a):
            return False
    return True


def _idf_table(items):
    df = {}
    for x in items:
        for tkn in x["_toks"]:
            df[tkn] = df.get(tkn, 0) + 1
    n = max(len(items), 1)
    return {tkn: math.log(1 + n / c) for tkn, c in df.items()}


EVENT_SYNONYMS = {
    "vows": "vow", "vowed": "vow",
    "promise": "vow", "promises": "vow", "promised": "vow",
    "pledge": "vow", "pledges": "vow", "pledged": "vow",
    "revenge": "retaliate", "retaliation": "retaliate", "retaliatory": "retaliate",
}


def event_tokens(title):
    # Normalize only for event comparison. Preserve titles and story IDs.
    tokens = frozenset(EVENT_SYNONYMS.get(t, t) for t in title_tokens(title))
    if "detention" in tokens and tokens & {"centre", "center", "facility", "camp"}:
        tokens = tokens | {"prison"}
    if tokens & {"tanker", "ship", "vessel"} and tokens & {"crew", "sailor", "seafarer"}:
        tokens = tokens | {"crew"}
        number = signatures(title).get("people-aboard")
        if number:
            tokens = tokens | {"crew-count-" + number}
        if tokens & {"hit", "struck", "targeted", "attacked"}:
            tokens = tokens | {"struck"}
    return tokens


def cluster_events(items, window_hours=30):
    """Assign eventKey to every item. Starts from the existing story groups and merges stories that report the
    same event in different words: IDF-weighted token overlap, within a time window, in the same theatre or country.
    A second pass joins clusters that the first pass split only because of the order it met the reports in."""
    kinetic = re.compile(r"\b" + KINETIC + r"\b", re.I)
    for x in items:
        x["_toks"] = event_tokens(x.get("title", ""))
        x["_ts"] = to_utc(x.get("t")) or datetime.now(timezone.utc)
        x["_kin"] = bool(kinetic.search(x.get("title", "")))
    idf = _idf_table(items)
    masses = {x["_toks"]: sum(map(idf.__getitem__, x["_toks"])) for x in items}
    places = {t for t in idf if GULF_TARGET.fullmatch(t) or CITY_ANCHOR.fullmatch(t)}

    max_gap = timedelta(hours=window_hours)

    def similarity(x, m, strict=False):
        """How strongly two reports read as one event, or 0.0 when they don't. Strict ignores the actor-and-place
        bridges, which suit single reports but would let two neighbouring stories about one actor fuse."""
        if abs(m["_ts"] - x["_ts"]) > max_gap:
            return 0.0
        shared = x["_toks"] & m["_toks"]
        if len(shared) < 2:
            return 0.0
        distinctive = shared - GENERIC_TOKENS
        if len(distinctive) < (2 if strict else 1):
            return 0.0
        overlap = sum(map(idf.__getitem__, shared))
        sim = overlap / (masses[x["_toks"]] + masses[m["_toks"]] - overlap)
        crew_match = ("crew" in shared and "struck" in shared and len(shared) >= 5
                      and any(word.startswith("crew-count-") for word in shared)
                      and bool(set(x.get("countries") or []) & set(m.get("countries") or [])))
        if (not crew_match and sim < (0.24 if strict else 0.18)) or conflict(x["title"], m["title"]) or not compatible_incidents(x["_toks"], m["_toks"]):
            return 0.0
        if crew_match:
            return max(0.3, sim)
        same_actor = set(x.get("entities") or []) & set(m.get("entities") or [])
        same_place = set(x.get("countries") or []) & set(m.get("countries") or [])
        # The same actor acting in the same country in the same window is one development told in
        # different words ("Saudi air defences down Houthi drones over Riyadh" and "Coalition intercepts
        # two Houthi drones launched at Riyadh"), even across theatres.
        shared_place = not places.isdisjoint(shared)
        kinetic_bridge = not strict and bool(x["_kin"] and m["_kin"] and same_place and (same_actor or shared_place))
        topic_bridge = not strict and bool(same_actor and same_place and x.get("tag") and x.get("tag") == m.get("tag"))
        # A gazetteer match bridges transliterations such as Hizbollah and Hezbollah
        # only when the headline also shares several distinctive event terms.
        threshold = 0.24 if same_actor and len(distinctive) >= 3 else 0.3
        if x["_kin"] or m["_kin"]:
            # Place, actor and generic action alone can span many different incidents.
            detail = set(distinctive) - INCIDENT_COMMON
            if not detail or (len(detail) < 2 and sim < 0.32 and not shared_place):
                return 0.0
        if kinetic_bridge:
            threshold = min(threshold, 0.18)
        elif topic_bridge:
            threshold = min(threshold, 0.2)
        if sim >= threshold and len(distinctive) >= (1 if kinetic_bridge else 2):
            return sim
        return 0.0

    from strategic_analysis import partition
    for item in items:
        item.pop("bulletinKey", None)
        item.pop("bulletinCredit", None)
    items, bulletins = partition(items)
    clusters, by_story = [], {}
    postings = {}
    for x in sorted(items, key=grade_rank):
        sid = x.get("story")
        profile = x.get("development")
        identity = (profile["type"], profile["subject"]) if profile else None
        cl = by_story.get(sid) if sid and not profile else None
        if cl and any(conflict(x["title"], m["title"]) for m in cl["members"]):
            cl = None
        if profile:
            cl = next((c for c in clusters if c["identity"] == identity
                       and all(abs((m["_ts"] - x["_ts"]).total_seconds()) <= window_hours * 3600
                               and not location_conflict(x["title"], m["title"])
                               and not site_conflict(x["title"], m["title"])
                               and not leader_conflict(x["title"], m["title"])
                               for m in c["members"])), None)
        if not profile and cl is None and len(x["_toks"]) >= 3:
            best, best_sim = None, 0.0
            # A viable match must share at least two words. Bit masks index the clusters
            # containing each term and preserve the original deterministic tie order.
            seen = candidates = 0
            for token in x["_toks"]:
                mask = postings.get(token, 0)
                candidates |= seen & mask
                seen |= mask
            while candidates:
                bit = candidates & -candidates
                candidates ^= bit
                c = clusters[bit.bit_length() - 1]
                if c["identity"] or not compatible_incidents(x["_toks"], c["toks"]):
                    continue
                if x.get("theatre") != c["theatre"] and not (set(x.get("countries") or []) & c["countries"]):
                    continue
                for m in c["members"]:
                    sim = similarity(x, m)
                    if sim > best_sim and not any(conflict(x["title"], other["title"]) for other in c["members"]):
                        best, best_sim = c, sim
            cl = best
        if cl is None:
            cl = {"members": [], "toks": set(), "theatre": x.get("theatre"), "countries": set(), "identity": identity}
            cl["_bit"] = 1 << len(clusters)
            clusters.append(cl)
        for token in x["_toks"] - cl["toks"]:
            postings[token] = postings.get(token, 0) | cl["_bit"]
        cl["members"].append(x)
        cl["toks"] |= x["_toks"]
        cl["countries"] |= set(x.get("countries") or [])
        if sid and not profile:
            by_story[sid] = cl
    for c in clusters:
        del c["_bit"]
    clusters = _join_split_clusters(clusters, similarity) + bulletins
    for c in clusters:
        first = min(c["members"], key=lambda m: (m["_ts"], m.get("url", "")))
        key = hashlib.sha1(canonical_url(first.get("url", "")).encode()).hexdigest()[:10]
        for m in c["members"]:
            m["eventKey"] = key
    return clusters


SPLIT_JOIN_SHARE = 0.25  # share of a smaller cluster's reports that must match the larger cluster


def _join_split_clusters(clusters, similarity):
    """Join clusters that report one event. The first pass is greedy, so the same story can open two clusters when
    its later wording arrives first, and a vote tracked as a development never takes in plain reports of its outcome
    ("Parliament approves Eisenkot's government" and "Eisenkot replaces Netanyahu as prime minister"). Two clusters
    join when a quarter of either one's multi-word reports match the other, they share a country, and
    neither is a different tracked development. A one-off roundup that names two stories can't bridge them."""
    def compatible(a, b):
        if a["identity"] and b["identity"]:
            return a["identity"] == b["identity"]
        tracked = a["identity"] or b["identity"]
        other = b if tracked is a["identity"] else a
        return not tracked or tracked[1] in other["countries"]

    # Strict comparison is symmetric. Build a mask of rows that can match a given
    # report once per snapshot instead of testing every row of a large cluster.
    strict_index = {}
    bit_for = {}
    articles = []
    for group in clusters:
        for row in group["members"]:
            bit = 1 << len(articles)
            articles.append(row)
            bit_for[id(row)] = bit
            for word in row["_toks"] - GENERIC_TOKENS:
                strict_index[word] = strict_index.get(word, 0) | bit
    masks = {id(c): sum(bit_for[id(r)] for r in c["members"]) for c in clusters}
    possible = {}

    def matches(x, a):
        key = id(x)
        if key not in possible:
            seen = mask = 0
            for word in x["_toks"] - GENERIC_TOKENS:
                posting = strict_index[word]
                mask |= seen & posting
                seen |= posting
            possible[key] = mask
        mask = possible[key] & masks[id(a)]
        while mask:
            bit = mask & -mask
            if similarity(x, articles[bit.bit_length() - 1], strict=True):
                return True
            mask ^= bit
        return False

    def covers(a, b):
        """Whether enough of b's multi-word reports match a report in a."""
        probes = [x for x in b["members"] if len(x["_toks"]) >= 3]
        need = max(1, math.ceil(SPLIT_JOIN_SHARE * len(probes)), min(2, len(probes)))
        for i, x in enumerate(probes):
            if len(probes) - i < need:
                break
            if matches(x, a):
                need -= 1
                if not need:
                    return True
        return False

    def same_incident(a, b):
        # Short titles can omit the location described by a longer report in their group.
        # Never merge on a number alone, or treat matching totals as verification.
        if a["identity"] or b["identity"]:
            return False
        shared = a["toks"] & b["toks"]
        if facilities.isdisjoint(shared):
            return False
        for x in a["members"]:
            count = casualty_count(x["title"])
            if count < 10 or not x.get("entities"):
                continue
            for y in b["members"]:
                if (abs((x["_ts"] - y["_ts"]).total_seconds()) <= 12 * 3600
                        and x.get("theatre") == y.get("theatre")
                        and set(x["entities"]).intersection(y.get("entities") or [])
                        and set(x.get("countries") or []).intersection(y.get("countries") or [])
                        and len(x["_toks"] & y["_toks"]) >= 3
                        and count == casualty_count(y["title"])):
                    return True
        return False

    # Only pairs sharing two distinctive terms can satisfy strict similarity.
    # The incident exception also admits a shared facility. Recheck affected pairs
    # after a pass that changed group membership, without revisiting unchanged pairs.
    facilities = frozenset().union(*INCIDENT_FACETS[1])
    changed = None
    while changed is None or changed:
        clusters.sort(key=lambda c: -len(c["members"]))
        live = (1 << len(clusters)) - 1
        targets = [0] * len(clusters)
        if changed is None:
            postings = {}
            for i, group in enumerate(clusters):
                for token in group["toks"] - GENERIC_TOKENS:
                    postings[token] = postings.get(token, 0) | (1 << i)
            for i, big in enumerate(clusters):
                seen = 0
                for token in big["toks"] - GENERIC_TOKENS:
                    mask = postings[token]
                    targets[i] |= mask if token in facilities else seen & mask
                    seen |= mask
        else:
            # Only a cluster grown in the preceding pass can create a new match.
            dirty = sum(1 << i for i,c in enumerate(clusters) if id(c) in changed)
            targets = [live if dirty & (1 << i) else dirty for i in range(len(clusters))]
        changed = set()
        for i, big in enumerate(clusters):
            if not (live & (1 << i)):
                continue
            candidates = targets[i] & live & ~((1 << (i+1)) - 1)
            while candidates:
                bit = candidates & -candidates
                candidates ^= bit
                small = clusters[bit.bit_length() - 1]
                if len(big["toks"] & small["toks"]) < 2:
                    continue
                if not (big["countries"] & small["countries"]) or not compatible(big, small):
                    continue
                if (compatible_incidents(big["toks"], small["toks"])
                        and (covers(big, small) or covers(small, big) or same_incident(big, small))
                        and not any(conflict(x["title"], y["title"]) for x in big["members"] for y in small["members"])):
                    masks[id(big)] |= masks[id(small)]
                    big["members"] += small["members"]
                    big["toks"] |= small["toks"]
                    big["countries"] |= small["countries"]
                    big["identity"] = big["identity"] or small["identity"]
                    live ^= bit
                    changed.add(id(big))
                    break
        if changed:
            clusters = [c for pos,c in enumerate(clusters) if live & (1 << pos)]
    return clusters


def grade_mix(members):
    counts = {}
    for m in members:
        g = m.get("grade") or "C3"
        counts[g] = counts.get(g, 0) + 1
    return dict(sorted(counts.items()))


# A headline that bundles several stories ("Middle East conflict: Eisenkot replaces Netanyahu as Israel PM;
# Saudi Arabia-Houthi strikes escalate") can be filed with either story but should not be the one it leads.
ROUNDUP_TITLE = re.compile(
    r";\s|\band other (?:middle east|mideast|regional|world|gulf) news\b|"
    r"\bnews (?:roundup|round-up|wrap)\b|,\s*(?:and\s+)?more\s*$|"
    r",\s+(?:UN|US|U\.S\.|UK|EU|China|Russia|Iran|Israel|Lebanon|Syria|Iraq|Saudi|Egypt)\s+(?:picks?|passes?|approves?|arrests?|hits?|strikes?|kills?|says?)\b",
    re.I,
)


def select_events(ranked, limit):
    """Widen the evidence index without changing scores or the briefing order."""
    if len(ranked) <= limit or limit <= BRIEFING_EVENTS:
        return ranked[:limit]
    selected = {e["key"] for e in ranked[:BRIEFING_EVENTS]}
    # One leading event per theatre and topic, even if it has a single report.
    seen = set()
    for event in ranked:
        for field in ("theatre", "tag"):
            facet = field, event.get(field)
            if facet[1] and facet not in seen and len(selected) < limit:
                selected.add(event["key"])
                seen.add(facet)
    for keep in (lambda e: e["evidence"].get("official") or e.get("primaryRecords"),
                 lambda e: e["size"] > 1, lambda e: True):
        for event in ranked:
            if len(selected) >= limit:
                break
            if keep(event):
                selected.add(event["key"])
    return [e for e in ranked if e["key"] in selected]


LIVE_PAGE_TITLE = re.compile(r"^[^:]{3,40}\b(?:latest|live)\s*:|\b(?:latest|live) updates\b|^(?:middle east|iran|gulf) (?:war|crisis|conflict)\s*:", re.I)
FRESH_LEAD_SIZE, FRESH_LEAD_HOURS = 6, 8


def lead_report(members):
    """The report whose headline stands for the story, with the latest toll when a later report of the same standing gives it in the
    same words: "Saudi airstrike kills 37 in Mocha" after "Saudi airstrike kills 28 in Mocha"."""
    lead = best_report(members)
    deaths = lambda m: claims.stated_counts(m.get("title", "")).get("deaths", 0)
    words = lambda m: re.sub(r"\d[\d,.]*", "#", m.get("title", "")).casefold().split()
    if not deaths(lead):
        return lead
    sided = lambda m: m.get("label") in {"state", "partisan"}
    later = [m for m in members if m["_ts"] > lead["_ts"] and deaths(m) > deaths(lead) and words(m) == words(lead)
             and grade_rank(m)[0] <= grade_rank(lead)[0] and sided(m) <= sided(lead)]
    return max(later, key=lambda m: m["_ts"], default=lead)


def best_report(members):
    """The report whose headline stands for the story: the event before reactions, round-ups and live pages, then the best
    grade, then an independent outlet before a state or partisan one, then one that comes with its own text (so the headline and its summary match), then the earliest.
    A long-running story is led from its latest hours, by the headline most of that reporting agrees with. In every story, a
    headline whose own claim no other newsroom reports gives way to one that several do (``shared_claim``)."""
    title = lambda m: m.get("title", "")
    # 2: a round-up or live page. 1: a reaction ("Arab Parliament condemns..."). 0: the event itself.
    plain = lambda m: 2 if ROUNDUP_TITLE.search(title(m)) or LIVE_PAGE_TITLE.search(title(m)) else int(bool(STATEMENT_ONLY.search(title(m)) or claims.reacts(title(m))))
    text = lambda m: not str(m.get("summary") or m.get("snippet") or "").strip()
    rank = lambda m: (grade_rank(m)[0], m.get("label") in {"state", "partisan"}, grade_rank(m)[1:], text(m), m["_ts"])
    first = min(members, key=lambda m: (plain(m), *rank(m)))
    newest = max(m["_ts"] for m in members)
    peers = lambda lead, rows: [m for m in rows if plain(m) <= plain(lead) and grade_rank(m)[0] == grade_rank(lead)[0]]
    if len(members) < FRESH_LEAD_SIZE or newest - first["_ts"] <= timedelta(hours=FRESH_LEAD_HOURS):
        return shared_claim(first, peers(first, members), members, rank)
    grade = grade_rank(first)[0]
    recent = [m for m in members if newest - m["_ts"] <= timedelta(hours=FRESH_LEAD_HOURS)]
    pool = [m for m in recent if not plain(m) and grade_rank(m)[0] == grade]
    if len(recent) < 3 or not pool:
        return shared_claim(first, peers(first, members), members, rank)
    pool = [m for m in pool if m.get("label") not in {"state", "partisan"}] or pool
    words = {id(m): event_tokens(title(m)) for m in recent}
    shared = lambda m: sum(len(words[id(m)] & words[id(o)]) / max(1, len(words[id(m)] | words[id(o)]))
                           for o in recent if o is not m)
    best = min(pool, key=lambda m: (-round(shared(m), 3), *rank(m)))
    return shared_claim(best, pool, members, rank)


SHARED_CLAIM = 3


def newsrooms_behind(lead, members):
    """The independent newsrooms whose headline reports the lead's own claim, the lead's included."""
    return independent_sources([m for m in sorted(members, key=grade_rank) if independent_report(m)
                                and (m is lead or claims.role(lead.get("title", ""), m.get("title", "")) == "carries")])


def shared_claim(lead, peers, members, rank):
    """The lead, unless its claim is its own alone and another report of the same standing has at least three newsrooms behind it.
    "Houthis say they targeted Riyadh as strikes kill seven in Taiz" does not head five reports of the Taiz strike."""
    if len(members) < SHARED_CLAIM or len(newsrooms_behind(lead, members)) > 1:
        return lead
    backing = {id(m): len(newsrooms_behind(m, members)) for m in peers if independent_report(m)}
    most = max(backing.values(), default=0)
    if most < SHARED_CLAIM:
        return lead
    return min((m for m in peers if backing.get(id(m), 0) >= max(SHARED_CLAIM, .6 * most)), key=rank)


def independent_report(row):
    """Whether a report can count towards corroboration at all."""
    return news_index.newsroom_eligible(row)


def mark_roles(lead, members):
    """Mark each report that does not carry the lead's claim: claimRole "reacts" or "related". Returns the ones that carry it.
    Reports of one tracked decision (a vote, a rate) carry it whatever their wording."""
    tracked = lead.get("development")
    same = lambda m: tracked and (m.get("development") or {}).get("stage") == tracked["stage"]
    carrying = []
    for m in members:
        m.pop("claimRole", None)
        found = "carries" if m is lead or same(m) else claims.role(lead.get("title", ""), m.get("title", ""))
        if found == "carries":
            carrying.append(m)
        else:
            m["claimRole"] = found
    return carrying


def claim_contests(rows, previous_items):
    """Bind both sides to current reports. A disappearing source cannot settle a claim."""
    import competing_claims
    from news_evidence import digest

    # Keep a pending question only while the same report still makes that claim.
    # Capture this before clearing annotations: stale editions can share rows.
    pending = {}
    paraphrases = set()
    for old in previous_items:
        if old.get("contestedCarrier"):
            paraphrases.add((old.get("url"), old.get("title")))
        if old.get("contestScope") and (identity := competing_claims.identity(old)):
            stamp = to_utc(old.get("contestSince") or old.get("t"))
            if stamp:
                pending.setdefault(identity, set()).add(stamp)
    pairs = competing_claims.pairs(rows)
    # A later retelling may lead the event. Show the chronologically
    # valid pair already found for that claim, never a premature denial.
    repeats = {}
    for row in sorted((r for r in rows if r.get("url") in pairs), key=lambda r: (r["_ts"], r["url"])):
        identity = competing_claims.identity(row)
        if not identity[1]:
            repeats.setdefault(identity, (row["_ts"], pairs[row["url"]]))
    contests = {}
    for row in rows:
        row.pop("contestScope", None)
        row.pop("contested", None)
        row.pop("contestSince", None)
        row.pop("contestedCarrier", None)
        if (row.get("url"), row.get("title")) in paraphrases:
            row["contestedCarrier"] = True
            row["contested"] = True
        if not pending and not pairs:
            continue
        url = row.get("url")
        if not (identity := competing_claims.identity(row)):
            continue
        pair = pairs.get(url)
        if not pair and identity in repeats and row["_ts"] >= repeats[identity][0]:
            pair = repeats[identity][1]
        if pair:
            contest = {"state": "active", "scope": pair["scope"],
                       "claim": digest(pair["claim"]), "challenge": digest(pair["challenge"])}
        elif identity in pending:
            # Keep the original time fixed so repeated reprints cannot roll
            # the warning forward to an unrelated later incident.
            window = timedelta(hours=competing_claims.classify(row["title"])[2])
            stamps = [s for s in pending[identity] if abs(row["_ts"] - s) <= window]
            if not stamps:
                continue
            row["contestSince"] = iso(min(stamps))
            contest = {"state": "unresolved", "scope": identity[2]}
        else:
            continue
        row.pop("contestedCarrier", None)
        row["contestScope"] = contest["scope"]
        row["contested"] = True
        contests[url] = contest
    return contests


def build_events(clusters, now, limit=MAX_EVENTS, candidates=(), previous_items=()):
    """Top clusters by rank = severity x source diversity x freshness of last development x best grade."""
    gn = " (via Google News)"
    events = []
    clusters_by_key = {}
    clusters = list(clusters)
    contests = claim_contests([r for c in clusters for r in c["members"]], previous_items)
    notices = [r for c in clusters for r in c["members"] if NOTICE_PLACE.match(r.get("title", ""))]
    for c in clusters:
        members = sorted(c["members"], key=lambda m: m["_ts"])
        eligible_leads = [m for m in members if digest_eligible(m)]
        lead = lead_report(eligible_leads or members)
        profile = None
        if c["identity"]:
            # A weakly sourced claim cannot replace credible live coverage on Today.
            eligible = [row for row in members if str(row.get("grade") or "")[:1] in {"A", "B"}
                        and row.get("label") not in {"partisan", "state"} and not is_secondary_aggregator(row)]
            profiled = [row for row in members if row.get("development")]
            tracked = min([row for row in eligible if row.get("development")] or profiled, key=lambda m: (
                -STAGE_RANK[m["development"]["stage"]], grade_rank(m), -m["_ts"].timestamp()
            ))
            # Plain reports joined to a tracked vote usually report its outcome ("Eisenkot replaces Netanyahu"),
            # so a profiled headline still at the pending stage must not lead the event over them.
            if len(profiled) == len(members) or tracked["development"]["stage"] == "reported-result":
                lead = tracked
            profile = lead.get("development")
        # Every report stays in the story, but only those that carry its headline's claim can corroborate it.
        carrying = mark_roles(lead, members)
        contest = contests.get(lead.get("url"))
        # A paraphrase outside the templates may win the lead. Do not
        # use a known disputed report to certify that new headline.
        # Bind unclassified carriers only to their own URL and headline.
        # Never use them to extend a warning to a new generation of reports.
        if any(m.get("contestScope") for m in carrying):
            for row in carrying:
                if not row.get("contestScope"):
                    row["contestedCarrier"] = True
        disputed_carrier = not contest and any(m.get("contestScope") or m.get("contestedCarrier") for m in carrying)
        if disputed_carrier:
            for row in carrying:
                if row is not lead and (row.get("contestScope") or row.get("contestedCarrier")):
                    row["claimRole"] = "related"
            carrying = [m for m in carrying if not m.get("claimRole")]
        if contest:
            import competing_claims
            incident, side, _ = competing_claims.identity(lead)
            for row in members:
                row["contested"] = True
                identity = competing_claims.identity(row)
                if identity and identity[:2] == (incident, not side):
                    row["claimRole"] = "related"
            carrying = [m for m in carrying if not m.get("claimRole")]
        sources = []
        for m in sorted(members, key=grade_rank):
            s = (m.get("source") or "").replace(gn, "")
            if s and s not in sources:
                sources.append(s)
        # Severity comes from credible reporting: a partisan, state, commentary or secondary aggregator headline cannot set it alone.
        credible = [m for m in carrying if independent_report(m)] or carrying
        sev = max(int(m.get("severity") or 1) for m in credible)
        non_attack_accident = (
            not any(ATTACK_CONTEXT.search(m.get("title", "")) for m in members)
            and (
                road_incident(lead.get("title", "")) or civil_disaster(lead.get("title", ""))
                or sum(1 for m in members if road_incident(m.get("title", "")) or civil_disaster(m.get("title", ""))) * 2 >= len(members)
            )
        )
        if non_attack_accident:
            sev = min(sev, 2)
        elif ROUNDUP_TITLE.search(lead.get("title", "")) and len(members) == 1:
            sev = min(sev, 2)
        last = members[-1]["_ts"]
        age_h = max((now - last).total_seconds() / 3600, 0)
        best = min(("ABCDEF".find((m.get("grade") or "C3")[0]) if (m.get("grade") or "C")[0] in "ABCDEF" else 9) for m in carrying)
        grade_factor = {0: 1.2, 1: 1.0}.get(best, 0.85)
        # Keep all URLs for comparison. A reprint must never manufacture corroboration.
        representatives = mark_provenance(members, carrying)
        # The ranking and the evidence label use one number: independent newsrooms that report the headline's claim.
        independent = list(representatives)
        evidence = evidence_of(carrying, lead, len(independent))
        # Publishers repeating an attributed account do not earn the
        # corroboration boost reserved for independently reported incidents.
        if lead.get("bulletinKey"):
            evidence.update(speaker="JMIC", status="attributed", origins=1,
                            confirmers=["JMIC"] if independent else [])
        diversity = min(1, len(independent)) if evidence.get("speaker") else len(independent)
        uncertain = disputed_carrier or claims.unverified(lead.get("title"))
        if uncertain:
            for row in members:
                row["contested"] = True
        if contest or uncertain:
            diversity = min(1, diversity)
        weight = sev
        # Reports can add corroboration without moving the event clock. A correction,
        # denial or new consequence advances it through the same detector as the timeline.
        step = struck_again(last_step(members, lead.get("title", "")), members, notices)
        fact_h = max(0, (now - step["_ts"]).total_seconds() / 3600)
        if all(map(key_events.skipped, members)):
            fact_h += NO_STEP_HOURS
        if profile and c["identity"]:
            origins = set(independent_sources([m for m in eligible if independent_report(m) and not m.get("claimRole")]))
            if not evidence.get("speaker") and not (contest or uncertain):
                diversity = max(min(4, len(origins - {""})), diversity if len(members) > len(profiled) else 0)
            if diversity >= 2 and fact_h < 18:
                floor = 4 if profile["stage"] == "reported-result" else 3.5
                weight = max(weight, floor if profile["type"] != "rate-decision" else floor - 1)
        support = ORIGIN_FACTORS[min(diversity, len(ORIGIN_FACTORS) - 1)]
        score = weight * support * (0.5 ** (fact_h / 24)) * grade_factor
        if not eligible_leads:
            score *= 0.35
        tally = lambda f: [k for k, _ in sorted(
            ((k, sum(1 for m in members for v in ([m.get(f)] if f in ("theatre", "tag") else (m.get(f) or [])) if v == k))
             for k in {v for m in members for v in ([m.get(f)] if f in ("theatre", "tag") else (m.get(f) or [])) if v}),
            key=lambda kv: (-kv[1], kv[0]))]
        countries = tally("countries")[:MAX_COUNTRIES]
        entities = tally("entities")[:MAX_ENTITIES]
        theatre = (tally("theatre") or [lead.get("theatre") or "gulf"])[0]
        tag_ = "Humanitarian" if non_attack_accident else (tally("tag") or [lead.get("tag") or ""])[0]
        # Keep every country for discovery. A secondary mention in a single
        # roundup must not turn an attack elsewhere into direct Gulf exposure.
        ranked_countries = countries
        if tag_ == "Conflict" and theatre not in {"gulf", "hormuz"}:
            ranked_countries = [code for code in countries if code not in GCC_STATES
                                or code in (lead.get("countries") or [])
                                or len(independent_sources([m for m in carrying if independent_report(m)
                                                            and code in (m.get("countries") or [])])) >= 2]
        material = material_kind(carrying, ranked_countries, theatre, tag_, sev, profile, lead=lead)
        assigned = any(m.get("theatreAssigned", True) for m in members)
        exposure = exposure_of(ranked_countries, theatre, tag_, assigned, lead.get("title", ""))
        # Rate decisions are official and checkable, so a C grade local report is enough for them.
        if material and not (best <= (2 if material == "rate-decision" else 1) or diversity >= 2):
            material = None
        if material:
            score *= MATERIAL_RANK_FACTOR
        score *= EXPOSURE_FACTOR[exposure]
        off = sum(bool(m.get("offTheatre")) for m in members) * 2 > len(members)
        if off:
            score *= OFF_THEATRE_RANK_FACTOR
        mix = grade_mix(members)
        timeline = sorted({m["url"]: m for m in [lead, *members[-5:]]}.values(), key=lambda m: m["_ts"]) if profile or len(members) > 6 else members[:6]
        event = {
            "key": members[0]["eventKey"],
            "digestEligible": bool(eligible_leads),
            "firstSeenAt": min(m.get("firstSeenAt") or m["t"] for m in members),
            "phase": "breaking" if len(members) == 1 and age_h < 2 else (
                "developing" if len(members) > 1 and (now - members[0]["_ts"]) < timedelta(hours=2) else "sustained"),
            "title": lead.get("title", ""),
            "theatre": theatre,
            # Where it happened, kept apart from "exposure" (who it affects): an Israeli vote can matter directly to
            # the Gulf and still be an Israeli story.
            "origin": theatre if assigned else "",
            "tag": tag_,
            "countries": countries,
            "entities": entities,
            "severity": sev,
            "first": members[0]["t"],
            "last": members[-1]["t"],
            "newFactAt": step["t"],
            "size": len(members),
            "grades": mix,
            "gradeMix": " · ".join(f"{n}×{g}" for g, n in mix.items()),
            "sources": sources[:12],
            "items": [m["url"] for m in members][:20],
            "timeline": [{"t": m["t"], "source": m.get("source", "").replace(gn, ""), "grade": m.get("grade") or "C3",
                          "title": m.get("title", ""), "url": m.get("url", "")} for m in timeline],
            "exposure": exposure,
            "evidence": evidence,
        }
        if off:
            event["offTheatre"] = True
        evidence["independentCount"] = len(independent)
        evidence["provenance"] = True
        if reacting := len({(m.get("source") or "").replace(gn, "") for m in members if m.get("claimRole") == "reacts"}):
            evidence["reactions"] = reacting
        if evidence["partisanOnly"]:
            labels = {m.get("label") for m in carrying}
            evidence["sourceScope"] = ("State media only" if labels == {"state"} else
                                       "Partisan media only" if labels == {"partisan"} else
                                       "Partisan or state media only" if labels <= {"partisan", "state"} else
                                       "No independent reporting")
        if not evidence["official"]:
            evidence["confirmers"] = independent[:2]
            interpretation = re.search(r"\b(?:into (?:a )?(?:new )?(?:round of )?uncertainty|raises? questions about|"
                                       r"casts? doubt on|faces? an uncertain future)\b", lead.get("title", ""), re.I)
            if (secondary_report(lead) or ANALYSIS_TITLE.search(lead.get("title", "")) or interpretation) and evidence["status"] == "confirmed":
                evidence["status"] = "reported"
            if evidence["status"] == "confirmed":
                if missing := unsupported_counts(lead, carrying):
                    evidence["unverifiedFigures"] = missing
                    evidence["status"] = "reported"
            if evidence["status"] == "confirmed" and (len(independent) < 2 or not eligible_leads
                    or lead.get("label") in {"state", "partisan", "analysis"}):
                evidence["status"] = "reported"
        evidence["contestChecked"] = True
        if contest:
            evidence.update(status="disputed", contest=contest, confirmers=[])
        elif uncertain:
            evidence.update(status="reported", confirmers=[], withheld=True)
        # Multiple accounts of the same assertion do not establish the outcome.
        # Keep early reports competitive and leave the evidence label untouched.
        event["score"] = round(score * (1 if evidence["status"] == "confirmed" else 0.85), 3)
        if profile and profile.get("stage") == "reported-result" and event["evidence"]["status"] == "confirmed":
            # The tracked development is what the reports establish: the vote or decision result itself.
            event["evidence"]["claim"] = "result"
        if material:
            event["material"] = {"kind": material, "label": MATERIAL_KINDS[material],
                                 "gulf": touches_gulf(material, ranked_countries, theatre, profile) and (assigned or bool(
                                     GCC_STATES.intersection(ranked_countries)) or material == "rate-decision")}
        if profile:
            event["development"] = {**profile, "title": TITLES[profile["type"]]}
            clusters_by_key[event["key"]] = members
        # Milestone timeline, evidence label, impact block and primary records for the News tab.
        news_index.annotate_event(event, members)
        events.append(event)
    events.sort(key=lambda e: (-e["score"], e["first"]))
    events = select_events(events, limit)
    for event in events:
        if profile := event.get("development"):
            members = clusters_by_key[event["key"]]
            profile["paths"] = coverage(profile, members, candidates)
            news_index.add_path_scenarios(event)
    return events


def enrich(items, now, gaz=None, previous_items=(), dates=None):
    """Add countries, entities, severity, sourceType and eventKey to every item, and return the top events[].
    Every field is optional for readers, and nothing already on an item is removed."""
    gaz = gaz or load_gazetteer()
    for x in items:
        title, summary = x.get("title", ""), x.get("summary", "")
        if not x.get("reportingOrigin") and (wire := reporting_origin(x.get("source", ""), summary)):
            x["reportingOrigin"] = wire
        countries, entities = tag_geo(title, summary, gaz)
        x["countries"], x["entities"] = countries, entities
        x["sourceType"] = source_type(x)
        x["severity"] = severity_of(title, summary, x.get("theatre", ""), x.get("label", ""), x.get("grade", ""))
        x["theatreAssigned"] = theatre_matched(title, summary)
        x["exposure"] = exposure_of(countries, x.get("theatre", ""), x.get("tag", ""), x["theatreAssigned"], title)
        x.pop("offTheatre", None)
        if off_theatre(title, summary):
            x["offTheatre"] = True
        title_countries, _ = tag_geo(title, "", gaz)
        if profile := recognise(title, title_countries, x.get("label")):
            x["development"] = profile
        else:
            x.pop("development", None)
    clusters = cluster_events(items)
    if dates is not None:
        from publisher_dates import mark_undated
        mark_undated([cluster["members"] for cluster in clusters], dates, family)
    events = build_events(clusters, now, candidates=items, previous_items=previous_items)
    for x in items:
        x.pop("_toks", None)
        x.pop("_ts", None)
        x.pop("_kin", None)
    return events


def tidy(items):
    """Apply today's editorial rules to every item, including those kept from earlier runs: drop paid placements and
    features, re-tag with the current topic rules, and blank summaries that are publisher furniture."""
    out = []
    for x in items:
        title = x.get("title", "")
        if not reader_safe_title(title) or wire_noise(title, x.get("label", "")):
            continue
        x["summary"] = usable_summary(x.get("summary", ""), title)
        if x.get("auto", True):
            x["tag"] = report_tag(title, x.get("summary", ""))
        out.append(x)
    return out


def iso(now):
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def held_guide_sources(path, holds):
    """Publish only guide-local reference IDs for withheld records."""
    if not holds:
        return {}
    withdrawn = {}
    for guide in path.glob("*.json"):
        doc = json.loads(guide.read_text(encoding="utf-8"))
        blocked = [key for key, row in (doc.get("sources") or {}).items() if not news_url_allowed(row, holds)]
        if blocked:
            withdrawn[guide.stem] = sorted(blocked)
    return withdrawn


def digest_decision(meta, current, candidate, now, catalog):
    """Compare (theatres, reports) with a bounded peak. A changed catalog starts a new baseline."""
    def live(stamp):
        date = to_utc(stamp)
        return date is not None and timedelta(0) <= now - date <= timedelta(hours=6)

    valid = (current[1] > 0 and live(meta.get("acceptedAt"))
             and meta.get("catalog", catalog) == catalog)
    peak, at = current[1], meta.get("acceptedAt")
    if (valid and live(meta.get("peakAt")) and meta.get("count") == peak
            and isinstance(meta.get("peak"), int) and meta["peak"] > peak):
        peak, at = meta["peak"], meta["peakAt"]
    if valid and (candidate[0] < current[0] or candidate[1] * 5 < peak * 4):
        return False, meta
    if not valid or candidate[1] >= peak:
        peak, at = candidate[1], iso(now)
    return True, dict(acceptedAt=iso(now), catalog=catalog, count=candidate[1], peak=peak, peakAt=at)


def protect_digest(previous, items, healthy, checked, holds, health, failed=False):
    """Reuse only an intact, allowed digest. Always re-evaluate evidence and review expiry."""
    now = to_utc(checked)
    old = previous.get("items", [])
    meta = previous.get("digestGuard") or {"acceptedAt": previous.get("lastSuccessfulCheck")}
    catalog = hashlib.sha256(json.dumps(sorted(feed_key(f) for f in FEEDS)).encode()).hexdigest()[:16]
    # Never restore a withdrawn item or an old version of a corrected report.
    versions = {r["url"]: (r.get("title"), r.get("summary")) for r in items}
    safe = (old and not holds and not previous.get("curatedOnly")
            and all(valid_source_route(r) and news_url_allowed(r, holds) and reader_safe_title(r["title"])
                    and editorial_keep(r["title"], r.get("source", ""))
                    and not wire_noise(r["title"], r.get("label", ""))
                    and relevance_keep(r["title"], norm_src(r.get("source", "").removesuffix(" (via Google News)")),
                                       r["url"], r.get("summary", ""), r.get("label", ""))
                    and (r["url"] not in versions or versions[r["url"]] == (r.get("title"), r.get("summary")))
                    for r in old))

    def size(rows):
        return len({r.get("theatre") for r in rows}), len(rows)

    good = bool(healthy and items and not failed)
    replace, guard = digest_decision(meta, size(old) if safe else (0, 0),
                                     size(items) if good else (0, 0), now, catalog)
    reason = "build-error" if failed or not healthy else "empty-rebuild" if not items else "gate-held"
    if not replace or not good:
        # Re-fetch changed documents next time, even if they returned validators this time.
        for entry in health.values():
            entry.pop("validator", None)
    if not replace:
        age = int((now - to_utc(meta["acceptedAt"])).total_seconds())
        return [dict(r) for r in old], guard, dict(state="stale", servedStale=True,
            staleAgeSeconds=age, staleReason=reason, attemptedAt=checked)
    if not good:
        guard = {"acceptedAt": None}
        if not healthy and not failed:
            old_urls = {x["url"] for x in old}
            items = [r for r in items if r["url"] not in old_urls]
        if failed:
            items = []
    return items, guard, dict(state="fresh" if good else "partial" if items else "unavailable",
                              servedStale=False, staleAgeSeconds=0, staleReason="", attemptedAt=checked)


def invalidate_missing_publishers(health, old):
    """A 304 cannot restore a publisher whose entire selection was evicted."""
    retained = {row.get("source") for row in old if not row.get("recoveryArea")}
    for feed in FEEDS:
        name, _, label = feed[:3]
        if name == "GN" or label != "regional" or norm_src(name) in retained:
            continue
        status = health.get(feed_key(feed), {})
        if status.get("candidates", 0) and status.get("status") in {"ok", "partial-undated"}:
            status.pop("validator", None)


def attach_incidents(feed, now, cache):
    """Add presentation links only. Evidence, event IDs, ranks and revisions stay independent."""
    from incident_links import link_incidents
    items, events = feed["items"], feed["events"]
    links = link_incidents(items, events, now, cache)
    incident_ids = {}
    for group in links:
        if group["kind"] != "matched":
            continue
        # Only strong matches share a display slot. Never follow a chain of possible links.
        identifier = "incident:" + min(group["keys"])
        for key in group["keys"]:
            if key in incident_ids:
                raise ValueError("Overlapping incident groups")
            incident_ids[key] = identifier
    for rows, field in ((items, "eventKey"), (events, "key")):
        for row in rows:
            if row.get(field) in incident_ids:
                row["incidentKey"] = incident_ids[row[field]]
    feed["incidentLinks"] = links


def refresh_headlines():
    try:
        with open(FEED_OUT, encoding="utf8") as f:
            previous = retire(json.load(f))
    except (OSError, ValueError):
        previous = {}
    now = datetime.now(timezone.utc)
    old = previous.get("items", [])
    # Links belong to a single edition. Retained reports and stale fallback events
    # must not inherit yesterday's conclusions, even when a source returns 304.
    for row in old + (previous.get("events") or []):
        row.pop("incidentKey", None)
    keys = {feed_key(f) for f in FEEDS}
    health = {k: v for k, v in (previous.get("health") or {}).items() if k in keys}
    holds = held_news_urls()
    if not old or holds or previous.get("curatedOnly"):
        for h in health.values():
            h.pop("validator", None)
    invalidate_missing_publishers(health, old)
    fresh_background = []
    new, reachable, attempted = collect(now, health, fresh_background)
    try:
        archive = json.loads(Path(FEED_OUT).with_name("wire-archive.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Wire archive unavailable: {type(error).__name__}", file=sys.stderr)
        archive = {}
    # Google News dates an old article anew when it indexes it again. Take the publisher's own date before anything is ranked.
    google_links, publisher_dates = previous.get("googleLinks") or {}, previous.get("publisherDates") or {}
    try:
        from publisher_dates import look_up, redate
        google_links, publisher_dates = look_up(
            [*({**row, "tag": report_tag(row.get("title", ""), "")} for row in new), *old,
             *(row for row in archive.get("items") or [] if row.get("tag") == "Conflict")], google_links, publisher_dates, budget=40, seconds=60)
        new, old = redate(new, publisher_dates), redate(old, publisher_dates)
    except Exception as error:  # A date lookup never stops the wire.
        print(f"Publisher dates unavailable: {type(error).__name__}", file=sys.stderr)
    background = [row for row in merge_background(fresh_background, previous.get("background") or [], now)
                  if news_url_allowed(row, holds)]
    allowed_old = [item for item in old if news_url_allowed(item, holds)]
    allowed_new = [item for item in new if news_url_allowed(item, holds)]
    # A failed or heavily degraded pass should not reset the wire's freshness clock.
    unusable = sum(h.get("lastOk") == iso(now) and h.get("status") in UNUSABLE_FEED_STATUSES
                   for h in health.values())
    usable = max(0, reachable - unusable)
    standby = sum(bool(h.get("standby")) for h in health.values())
    expected = len(FEEDS) - standby
    healthy = attempted and usable * 2 >= attempted and usable * 4 >= expected
    checked = iso(datetime.now(timezone.utc))
    from reviewed_evidence import load_reviews, select_reviews
    try:
        reviews, blocked = select_reviews(load_reviews(), now, lambda source: news_url_allowed(source, holds), to_utc)
    except Exception as error:
        print(f"review registry unavailable: {type(error).__name__}", file=sys.stderr)
        reviews, blocked = None, set()
    arrivals = archive_arrivals(archive, now, holds) if reachable and not previous.get("curatedOnly") else {}
    filtered_summaries = set()
    candidate = tidy(collapse_report_sections(merge(allowed_new, allowed_old, now, reviews, blocked,
                                                   arrivals=arrivals, filtered_summaries=filtered_summaries))) if reachable else []
    items, guard, coverage_status = protect_digest(previous, candidate, healthy, checked, holds, health)
    try:
        events = enrich(items, now, previous_items=previous.get("items", []), dates=publisher_dates)
    except Exception as e:
        print("enrich failed:", repr(e)[:120], file=sys.stderr)
        items, guard, coverage_status = protect_digest(previous, candidate, healthy, checked, holds, health, failed=True)
        events = [dict(event) for event in previous.get("events", [])] if items else []
    healthy = coverage_status["state"] == "fresh"
    deferred = sum(h.get("deferredAt") == iso(now) and h.get("status") == "deferred" for h in health.values())
    # Freshness and provider availability are independent. Report both and
    # keep the last successful collection clock for a usable partial build.
    coverage_status["partialSources"] = usable < expected
    coverage_status["providerDegraded"] = bool(deferred or usable * 5 < expected * 4)
    if healthy and coverage_status["providerDegraded"]:
        coverage_status["state"] = "partial"
    from news_evidence import SCHEMA, prepare, scoped_updates
    try:
        if reviews is None:
            raise ValueError("review registry unavailable")
        prepare(items, events, old, previous.get("events", []), checked, reviews, blocked,
                filtered_summaries=filtered_summaries)
        cutoff = iso(now - timedelta(hours=24))
        brief_claims = scoped_updates(items, events, cutoff, limit=8)
        market_claims = scoped_updates(items, events, cutoff, limit=4, tags={"Energy", "Markets", "Shipping"})
    except Exception as error:
        print(f"wire evidence unavailable: {type(error).__name__}", file=sys.stderr)
        reviews = None
        brief_claims, market_claims = [], []
        for row in items:
            row.pop("approvedUpdate", None)
        for event in events:
            event.pop("evidenceRevision", None)
    try:
        guide_withdrawals = held_guide_sources(Path(FEED_OUT).parent / "guides", holds)
    except (OSError, ValueError, TypeError, AttributeError):
        # A missing withdrawal map causes the reader to suppress derived guide text under an active hold.
        guide_withdrawals = None
    recovery_results(health, items, now, coverage_status["state"] == "fresh" and not holds)
    resting = sorted((h.get("name", k), h.get("next")) for k, h in health.items()
                     if h.get("next") and not h.get("standby"))
    unchanged = sum(h.get("unchanged", False) and h.get("lastOk") == iso(now) for h in health.values())
    feed = {
        "coverage": coverage_status,
        "digestGuard": guard,
        "updated": checked if not coverage_status["servedStale"] and items != old else previous.get("updated"),
        "checkedAt": checked,
        "lastSuccessfulCheck": checked if healthy else previous.get("lastSuccessfulCheck", previous.get("updated")),
        "sources": {"usable": usable, "standby": standby, "deferred": deferred, "unchanged": unchanged, "reachable": reachable, "configured": len(FEEDS), "attempted": attempted,
                    "resting": [{"name": n, "until": u} for n, u in resting]},
        "curatedOnly": bool(holds),
        "heldTitleKeys": sorted(getattr(holds, "titles", ())),
        "moderationRevision": moderation_revision(holds),
        "guideWithdrawals": guide_withdrawals,
        "newsEvidenceSchema": SCHEMA,
        "briefClaimIds": [row["approvedUpdate"]["claimId"] for row in brief_claims],
        "marketClaimIds": [row["approvedUpdate"]["claimId"] for row in market_claims],
        "latestPublishedAt": max((x["t"] for x in items if (published := to_utc(x.get("t"))) and published <= now), default=None),
        "latestFirstSeenAt": max((x["firstSeenAt"] for x in items if x.get("firstSeenAt")), default=None),
        "stories": len({x.get("story") for x in items}),
        "count": len(items),
        "health": health,
        "events": events,
        "items": items,
        "background": background,
        "publisherDates": publisher_dates,
    }
    if not holds and not feed.get("curatedOnly"):
        try:
            path = Path(FEED_OUT).with_name("situation-assessments.json")
            cache = json.loads(path.read_text(encoding="utf-8")).get("storySimilarity")
        except (OSError, ValueError, AttributeError):
            cache = None
        try:
            from story_links import link_events
            try:
                feed["storyLinks"] = link_events(events, items, now, cache)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                feed["storyLinks"] = link_events(events, items, now)
        except Exception as error:
            print(f"Related coverage unavailable: {type(error).__name__}", file=sys.stderr)
        if healthy and reviews is not None and not coverage_status["servedStale"]:
            try:
                attach_incidents(feed, now, cache)
            except Exception as error:
                print(f"Incident links unavailable: {type(error).__name__}", file=sys.stderr)
    from news_evidence import publisher_previews
    if reviews is not None and not holds:
        feed["publisherPreviews"] = publisher_previews(items, set(reviews) | set(blocked))
    from coverage_log import coverage_log, source_scores
    feed["publisherCoverage"] = coverage_log(feed, previous)
    feed["sourceScores"] = source_scores(feed)
    try:
        from coverage_log import story_history
        feed["storyHistory"] = story_history(feed, archive, now, holds)
    except (OSError, TypeError, ValueError, KeyError, AttributeError) as error:
        print(f"Story history unavailable: {type(error).__name__}", file=sys.stderr)
    try:
        from story_background import background
        feed["storyBackground"] = background(feed, Path(FEED_OUT).parent / "guides")
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        print(f"Guide background unavailable: {type(error).__name__}", file=sys.stderr)
    try:
        from google_links import resolve, rows_in
        # Wire rows first, so they get the lookup budget; then every other Google link the site draws.
        others = []
        for name in ("desk.json", "theatre-levels.json"):
            try:
                others.append(json.loads(Path(FEED_OUT).with_name(name).read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        rows = items + rows_in(feed.get("background"), feed.get("storyHistory"), *others)
        feed["googleLinks"] = resolve(rows, google_links)
    except Exception as error:  # A link lookup never stops the wire.
        print(f"Publisher links unavailable: {type(error).__name__}", file=sys.stderr)
    try:
        # One attributed publisher summary per story, read by the story view (data/summaries.json).
        from story_summaries import refresh as refresh_summaries
        excluded = set(reviews or ()) | set(blocked or ())   # withheld or editor-reviewed reports
        refresh_summaries(feed, Path(FEED_OUT).with_name("summaries.json"), excluded=excluded, previous_feed=previous,
                          held=bool(holds) or bool(feed.get("curatedOnly")) or reviews is None)
    except Exception as error:  # A missing summary never stops the wire.
        print(f"Story summaries unavailable: {type(error).__name__}", file=sys.stderr)
    # Discovery only. Never pass original-language headlines to event ranking,
    # alerts, model prompts or the digest freshness calculation. Do not carry
    # this section forward from a previous edition when checks fail.
    if healthy and not holds and reviews is not None:
        try:
            import regional_news
            feed["regional"] = regional_news.collect(now, get, to_utc, canonical_url, blocked=blocked)
            regional_news.attach_to_events(feed["events"], feed["regional"])
        except Exception as error:
            print(f"Regional headlines unavailable: {type(error).__name__}", file=sys.stderr)
    if healthy and not feed["curatedOnly"] and not coverage_status["servedStale"]:
        feed["conflictWindows"] = conflict_windows(items, events, to_utc(feed["lastSuccessfulCheck"]))
    write_json(FEED_OUT, feed, separators=(",", ":"), newline=False)
    # The page compares these two dates with its own copy before it downloads the whole wire a second time.
    write_json(Path(FEED_OUT).with_name("feed-stamp.json"),
               {key: feed[key] for key in ("checkedAt", "lastSuccessfulCheck")}, separators=(",", ":"))
    try:
        # The slim story index the News tab reads first (data/news.json); feed.json stays for Status and fallback.
        news_index.refresh(feed, Path(FEED_OUT).with_name("news.json"))
    except Exception as error:  # A missing index never stops the wire; the page falls back to feed.json.
        print(f"News index unavailable: {type(error).__name__}", file=sys.stderr)
    # A measurement failure does not interrupt the wire.
    if Path(FEED_OUT).parent == Path(ROOT) / "data":
        from evidence_quality import record_day
        quality_path = Path(FEED_OUT).with_name("evidence-quality.json")
        try:
            existing = json.loads(quality_path.read_text(encoding="utf-8")) if quality_path.exists() else {}
            updated = record_day(record_day(existing, previous), feed)
            if updated != existing:
                write_json(quality_path, updated)
        except (OSError, TypeError, ValueError, KeyError, AttributeError) as error:
            print(f"wire quality measurement unavailable: {type(error).__name__}", file=sys.stderr)
    print(f"feeds unchanged (304): {unchanged}, approved updates: {sum(bool(r.get('approvedUpdate')) for r in items)}")
    print(f"feed: {reachable}/{attempted} attempted sources reachable ({len(FEEDS)} configured, {len(resting)} resting), "
          f"{len(new)} candidates, {len(items)} kept in {feed['stories']} stories")
    for n, u in resting:
        print("  resting:", n, "until", u)


def conflict_windows(items, events, now):
    """Distinct active conflict clusters per period, indexed to this edition only."""
    origins = {e["key"]: e["origin"] for e in events
               if e.get("key") and e.get("origin") and e.get("tag") == "Conflict"
               and not e.get("offTheatre")}
    periods = {}
    for row in items:
        key = row.get("eventKey")
        if key not in origins or row.get("offTheatre") or row.get("tag") != "Conflict":
            continue
        stamp = to_utc(row.get("publishedAt") or row.get("t"))
        if not stamp or not now - timedelta(hours=12) < stamp <= now:
            continue
        slot = int(stamp <= now - timedelta(hours=6))
        bucket = periods.setdefault(origins[key], [{}, {}])[slot]
        bucket[key] = max(stamp, bucket.get(key, stamp))
    return {"asOf": iso(now), "hours": 6, "byTheatre": {
        theatre: [sorted(group, key=lambda k: (-group[k].timestamp(), k)) for group in pair]
        for theatre, pair in sorted(periods.items())
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headlines-only", action="store_true", help="kept for workflow compatibility; TV metadata now comes from scripts/refresh_tv.py")
    parser.parse_args()
    refresh_headlines()


if __name__ == "__main__":
    main()
