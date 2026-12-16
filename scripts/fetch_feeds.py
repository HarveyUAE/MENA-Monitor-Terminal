#!/usr/bin/env python3
"""Collect MENA headlines from public RSS feeds into data/feed.json (run every 15 minutes by GitHub Actions).
Also refreshes data/tv.json (YouTube channel ids and active live video ids for the live TV wall).
Standard library only. Usage: python scripts/fetch_feeds.py"""
import urllib.error, urllib.request
from collections import defaultdict
from functools import lru_cache
import argparse, hashlib, html, json, math, os, re, sys, threading, time
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from digest_quality import conflict, digest_eligible, independent_sources, signatures, retrospective_feature
from atomic_io import write_json  # noqa: E402
from taxonomy import (CITY_ANCHOR, STATE_ANCHOR, THEATRES, TRANSMISSION, classify_scored,  # noqa: E402,F401
                      classify_theatre, theatre_matched, theatres_of)
from developments import STAGE_RANK, TITLES, coverage, recognise  # noqa: E402
from safe_http import (MAX_BODY_BYTES, MAX_DECOMPRESSED_BYTES, FetchError, SafeRedirect, UnsafeURL,  # noqa: E402,F401
                       _public_host, bounded_decompress, fetch_bytes, open_url, read_capped)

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
    ("Jordan News", "https://www.jordannews.jo/rss", "regional", "C3"),
    ("Syria Direct", "https://syriadirect.org/feed/", "regional", "C3"),
    ("The Syrian Observer", "https://syrianobserver.com/feed", "regional", "C3"),
    ("Palestine News Network", "https://english.pnn.ps/feed", "regional", "C3", 168),
    ("IRNA", "https://en.irna.ir/rss", "state", "C3"),
    ("Mehr News", "https://en.mehrnews.com/rss", "state", "C3"),
    ("Yemen Online", "https://yemenonline.info/feed", "regional", "C3"),
    ("Sana'a Center", "https://sanaacenter.org/feed/", "analysis", "C3"),
    # scripts/sample_news.py pins these two in its publisher panel, so they stay listed. +972 answers 403 to our requests
    # (its Google News site: search below is the working path) and The Public Source rarely names the region in a title.
    ("+972 Magazine", "https://www.972mag.com/feed/", "analysis", "C3"),
    ("The Public Source", "https://thepublicsource.org/feed/", "analysis", "C3"),
    ("Doha News", "https://dohanews.co/feed/", "regional", "B3"),
    ("Oman Observer", "https://www.omanobserver.om/rssFeed/1", "regional", "C3"),
    ("Ynetnews", "https://www.ynetnews.com/Integration/StoryRss3089.xml", "regional", "C3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml", "regional", "B3"),
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss", "global", "B2"),
    ("BBC News", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", "global", "B2"),
    ("Financial Times", "https://www.ft.com/middle-east-north-africa?format=rss", "global", "B2"),
    ("Financial Times", "https://www.ft.com/world/mideast?format=rss", "global", "B2"),
    ("Semafor", "https://www.semafor.com/rss.xml", "global", "B3"),
    ("Al-Monitor", "https://www.al-monitor.com/rss", "regional", "B3"),
    ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", "regional", "B3"),
    ("Amwaj.media", "https://amwaj.media/rss", "regional", "B3"),
    ("The New Arab", "https://www.newarab.com/rss", "regional", "C3"),
    ("Radio Dabanga", "https://www.dabangasudan.org/en/feed", "regional", "B3"),
    ("Sudans Post", "https://www.sudanspost.com/feed/", "regional", "C3"),
    # Partisan: Palestinian-leaning commentary and news, graded and labelled like the other partisan outlets.
    ("Middle East Monitor", "https://www.middleeastmonitor.com/feed/", "partisan", "C3"),
    ("GN", G + "site:sudantribune.com+when:2d", "aggregator", None),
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
    ("Khaleej Times", "https://www.khaleejtimes.com/stories.rss?section=business", "business", "B3"),
    ("Khaleej Times", "https://www.khaleejtimes.com/stories.rss?section=world", "regional", "B3"),
    ("Khaleej Times", "https://www.khaleejtimes.com/stories.rss?section=uae", "regional", "B3"),
    ("Saudi Gazette", "https://saudigazette.com.sa/rssFeed/74", "regional", "C3"),
    ("Asharq Al-Awsat", "https://english.aawsat.com/feed", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/news/mena/?outputType=xml", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/business/economy/?outputType=xml", "business", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/business/energy/?outputType=xml", "business", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/business/markets/?outputType=xml", "business", "B3"),
    ("Daily News Egypt", "https://www.dailynewsegypt.com/feed/", "regional", "C3"),
    ("EnterpriseAM Egypt", "https://enterpriseam.com/egypt/feed/", "business", "B3"),
    ("EnterpriseAM UAE", "https://enterpriseam.com/uae/feed/", "business", "B3"),
    ("EnterpriseAM KSA", "https://enterpriseam.com/ksa/feed/", "business", "B3"),
    ("OilPrice", "https://oilprice.com/rss/main", "business", "C3"),
    ("Splash247", "https://splash247.com/category/region/middle-east/feed/", "business", "B3"),
    ("Hellenic Shipping News", "https://www.hellenicshippingnews.com/category/shipping-news/oil-energy/feed/", "business", "C3"),
    ("gCaptain", "https://gcaptain.com/feed/", "business", "B3"),
    ("Maritime Executive", "https://maritime-executive.com/articles.rss", "business", "B3"),
    ("Middle East Eye", "https://www.middleeasteye.net/rss", "partisan", "C3"),
    ("Iran International", "https://www.iranintl.com/en/feed", "partisan", "C3"),
    ("GN", G + "site:reuters.com+(Iran+OR+Hormuz+OR+Houthi+OR+Gulf+OR+Saudi+OR+Kuwait+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:apnews.com+(Iran+OR+Hormuz+OR+Houthi+OR+Kuwait+OR+Saudi+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:arabnews.com+when:1d", "aggregator", None),  # fallback for Arab News
    ("GN", G + "site:khaleejtimes.com+when:1d", "aggregator", None),  # fallback for Khaleej Times
    ("GN", G + "site:lloydslist.com+when:2d", "aggregator", None),
    ("GN", G + "site:mees.com+when:7d", "aggregator", None, 168),
    ("GN", G + "(Lebanon+OR+Syria+OR+Hezbollah+OR+Gaza)+when:1d", "aggregator", None),
    ("GN", G + "(Sudan+OR+Libya+OR+Iraq+oil)+when:1d", "aggregator", None),
    # --- Official and international bodies (primary sources) ---
    ("UN News", "https://news.un.org/feed/subscribe/en/news/region/middle-east/feed/rss.xml", "official", "A2"),
    ("Arab News", "https://www.arabnews.com/rss.xml", "regional", "B3"),
    ("Gulf Times", "https://www.gulf-times.com/rssFeed/2", "regional", "C3"),
    ("Enab Baladi", "https://english.enabbaladi.net/feed/", "regional", "C3"),
    ("Atlantic Council", "https://www.atlanticcouncil.org/category/blogs/menasource/feed/", "analysis", "B3"),
    ("Crisis Group", "https://www.crisisgroup.org/rss.xml", "analysis", "B2"),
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
    ("GN", G + "site:imf.org+(Middle+East+OR+UAE+OR+Saudi+OR+Egypt+OR+Gulf+OR+Lebanon+OR+Iraq)+when:14d", "aggregator", None, 336),
    # --- Economic statecraft, trade and cross-border capital ---
    ("GN", G + "(sanctions+OR+sanctioned+OR+designated+OR+OFAC+OR+OFSI+OR+%22asset+freeze%22)+(Iran+OR+Houthi+OR+Hezbollah+OR+IRGC+OR+Hamas+OR+Syria+OR+Iraq+OR+Sudan+OR+UAE+OR+Dubai)+when:1d", "aggregator", None),
    # --- Shipping, energy, Gulf money ---
    ("GN", G + "(UKMTO+OR+%22Red+Sea%22+OR+Hormuz+OR+%22Bab+el-Mandeb%22+OR+Suez)+(vessel+OR+tanker+OR+ship+OR+shipping+OR+seized+OR+attack)+when:1d", "aggregator", None),
    ("GN", G + "(OPEC%2B+OR+%22OPEC+Plus%22+OR+Aramco+OR+ADNOC+OR+QatarEnergy+OR+%22Gulf+LNG%22)+when:1d", "aggregator", None),
    ("GN", G + "site:argusmedia.com+(Middle+East+OR+Saudi+OR+Iraq+OR+Iran+OR+UAE+OR+Opec+OR+Qatar)+when:3d", "aggregator", None),
    ("GN", G + "(PIF+OR+Mubadala+OR+ADIA+OR+ADQ+OR+%22Qatar+Investment+Authority%22+OR+%22Kuwait+Investment+Authority%22+OR+%22sovereign+wealth+fund%22)+(Saudi+OR+UAE+OR+Qatar+OR+Kuwait+OR+Abu+Dhabi)+when:2d", "aggregator", None, 120),
    ("GN", G + "(Tadawul+OR+%22Dubai+Financial+Market%22+OR+%22Abu+Dhabi+Securities+Exchange%22+OR+%22Gulf+bourses%22+OR+%22Gulf+stocks%22+OR+sukuk+OR+%22Gulf+IPO%22)+when:2d", "aggregator", None),
    # --- Country depth: national outlets the direct feeds miss ---
    # Khaleej Times and Saudi Gazette now come direct. Al Arabiya English stays on Google News (no direct feed
    # is fetched). Zawya has no feed, so it gets its own query and the strictest relevance threshold.
    # Outlets whose own feed blocks or breaks our requests, read through Google News site: searches instead.
    ("GN", G + "site:972mag.com+when:3d", "analysis", None),
    ("GN", G + "site:arabianbusiness.com+when:2d", "aggregator", None),
    ("GN", G + "site:france24.com/en+(Iran+OR+Israel+OR+Gaza+OR+Lebanon+OR+Syria+OR+Yemen+OR+Iraq+OR+Gulf+OR+%22Middle+East%22)+when:1d", "aggregator", None),
    # ReliefWeb (UN OCHA) humanitarian updates. Its RSS answers our client with an AWS WAF challenge (HTTP 202, empty
    # body) although curl is served, so it is read through Google News. One search covers the six crisis countries.
    ("GN", G + "site:reliefweb.int+(Sudan+OR+Yemen+OR+Syria+OR+Gaza+OR+%22occupied+Palestinian%22+OR+Lebanon+OR+Libya)+when:3d", "aggregator", None, 168),
    # State news agencies: official statements, so they stay labelled state and must clear the strictest threshold.
    ("GN", G + "(site:wam.ae+OR+site:spa.gov.sa+OR+site:qna.org.qa+OR+site:kuna.net.kw)+when:2d", "aggregator", None),
    ("GN", G + "site:english.alarabiya.net+when:1d", "aggregator", None),
    ("GN", G + "site:zawya.com+(sukuk+OR+%22central+bank%22+OR+IPO+OR+Tadawul+OR+ADX+OR+DFM+OR+sanctions+OR+oil)+when:1d", "aggregator", None),
    ("GN", G + "(site:thepeninsulaqatar.com+OR+site:timesofoman.com+OR+site:gdnonline.com+OR+site:kuwaittimes.com+OR+site:dohanews.co)+when:2d", "aggregator", None),
    ("GN", G + "(site:today.lorientlejour.com+OR+site:jordantimes.com+OR+site:rudaw.net+OR+site:english.ahram.org.eg)+when:1d", "aggregator", None),
    ("GN", G + "site:moroccoworldnews.com+when:2d", "aggregator", None),
    # --- Defence and analysis (slower, deeper) ---
    ("GN", G + "(site:breakingdefense.com+OR+site:thedefensepost.com+OR+site:defensenews.com)+(Iran+OR+Israel+OR+Gulf+OR+Saudi+OR+UAE+OR+Houthi+OR+Yemen+OR+Iraq+OR+Syria+OR+Qatar+OR+Turkey)+when:3d", "aggregator", None),
    ("GN", G + "(site:crisisgroup.org+OR+site:mei.edu+OR+site:washingtoninstitute.org+OR+site:agsi.org+OR+site:carnegieendowment.org+OR+site:ecfr.eu+OR+site:chathamhouse.org+OR+site:atlanticcouncil.org)+(Iran+OR+Gulf+OR+Saudi+OR+UAE+OR+Yemen+OR+Iraq+OR+Syria+OR+Lebanon+OR+Israel+OR+Sudan+OR+Libya+OR+Egypt)+when:7d", "analysis", None),
]
# Google News site: searches that only stand in for a direct feed. They run while the direct feed is failing, and
# while it works the outlet's Google News copies are dropped, so readers land on the publisher's own link.
GN_FALLBACK = {
    G + "site:arabnews.com+when:1d": "Arab News",
    G + "site:khaleejtimes.com+when:1d": "Khaleej Times",
}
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
    "U.S. Department of State", "U.S. Central Command", "ReliefWeb",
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
    "Hellenic Shipping News", "Maritime Executive",
}
OFFICIAL = {"U.S. Department of the Treasury", "Treasury", "IMF", "UN News", "OFAC", "OFSI", "ReliefWeb",
            "U.S. Department of State", "U.S. Central Command"}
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
    "The Washington Institute": "B3", "Carnegie Endowment": "B3", "Chatham House": "B3", "ECFR": "B3",
    "Atlantic Council": "B3", "AGSIW": "B3", "Breaking Defense": "B3", "Defense News": "B3",
    "Stimson Center": "B3", "World Politics Review": "B3", "Geopolitical Monitor": "C3",
    "Responsible Statecraft": "C3", "War on the Rocks": "C3", "The Diplomat": "C3", "France 24": "B3", "ReliefWeb": "B2",
    "U.S. Department of the Treasury": "A1", "Treasury": "A1", "OFAC": "A1", "OFSI": "A1", "IMF": "A2", "UN News": "A2",
    "U.S. Department of State": "A2", "U.S. Central Command": "A2",
}
SRC_ALIAS = {
    "International Monetary Fund | IMF": "IMF",
    "Crude Oil Prices Today | OilPrice.com": "OilPrice",
    "www.thenationalnews.com": "The National",
    "Al Jazeera": "Al Jazeera English",
    "www.mees.com": "MEES", "mees.com": "MEES",
    "ASHARQ AL-AWSAT English": "Asharq Al-Awsat",
    "Times of Israel": "The Times of Israel",
    "Associated Press": "AP News",
    "Bloomberg.com": "Bloomberg",
    "Fana News -": "Fana News",
    "Al Arabiya English": "Al Arabiya English", "english.alarabiya.net": "Al Arabiya English",
    "The Peninsula Qatar": "The Peninsula", "Gulf Daily News Online": "Gulf Daily News", "GDN Online": "Gulf Daily News",
    "L'Orient Today": "L'Orient Today", "L’Orient Today": "L'Orient Today", "Ahram Online - Ahram Online": "Ahram Online",
    "Hürriyet Daily News": "Hurriyet Daily News", "Enab Baladi English": "Enab Baladi",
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
    "The Legal 500": "Legal 500", "www.wam.ae": "WAM", "Emirates News Agency - WAM": "WAM", "AFP.com": "AFP", "DW.com": "DW", "MEED": "Middle East Economic Digest",
    "The Banker": "TheBanker.com", "Gulf Business Magazine": "Gulf Business", "Forbes Middle East English": "Forbes Middle East",
    # The same outlet is spelt differently by its own feed and by Google News. Folded here so a Google News copy is
    # recognised as the same newsroom, not as a second source (see outlet() and prefer_direct()).
    "BBC": "BBC News", "BBC.com": "BBC News", "bbc.com": "BBC News", "BBC News World": "BBC News",
    "FRANCE 24": "France 24", "France 24 English": "France 24", "france24.com": "France 24",
    "Haaretz.com": "Haaretz", "haaretz.com": "Haaretz", "timesofisrael.com": "The Times of Israel",
    "The Financial Times": "Financial Times", "FT": "Financial Times", "ft.com": "Financial Times",
    "middleeasteye.net": "Middle East Eye",
    "al-monitor.com": "Al-Monitor", "The National News": "The National",
    "Reuters.com": "Reuters", "reuters.com": "Reuters", "apnews.com": "AP News", "AP": "AP News",
    "arabnews.com": "Arab News", "Arab News PK": "Arab News", "aljazeera.com": "Al Jazeera English",
    "newarab.com": "The New Arab",
    "972mag.com": "+972 Magazine", "Arabian Business": "Arabian Business",
    "arabianbusiness.com": "Arabian Business", "middleeastmonitor.com": "Middle East Monitor", "sudanspost.com": "Sudans Post",
    "wam.ae": "WAM", "spa.gov.sa": "Saudi Press Agency", "وكالة الأنباء السعودية": "Saudi Press Agency",
    "qna.org.qa": "QNA", "كونا": "KUNA", "kuna.net.kw": "KUNA", "Kuwait News Agency": "KUNA", "Kuwait News Agency (KUNA)": "KUNA",
}
# Sources whose feed is mostly job notices, training offers and programme documents. An item must match a topic tag.
TOPIC_REQUIRED = {"ReliefWeb"}
STATE = {
    "WAM", "Emirates News Agency", "QNA", "Sharjah24", "Tehran Times", "Press TV", "PressTV", "IRNA", "Mehr News", "Tasnim News Agency",
    "Fars News Agency", "وكالة الأنباء السعودية", "Saudi Press Agency", "Anadolu Agency", "KUNA",
}
PARTISAN = {"Middle East Eye", "Iran International", "IranWire", "thecradle.co", "Middle East Monitor"}
# Outlets whose headlines are mostly press releases, protocol and trade-press filler. They must clear a higher
# relevance score (4 instead of 3). Gulf News and Khaleej Times are trusted and keep the default: their
# noise is removed by section feeds and URL-path rules instead.
STRICTEST = {"Gulf Times", "The Peninsula", "Daily News Egypt", "Hellenic Shipping News", "Splash247",
             "Maritime Executive", "WAM", "Sharjah24", "Gulf Today", "Forbes Middle East", "Zawya",
             "Saudi Press Agency", "QNA", "KUNA"}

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
    r"\b(?:capital (?:controls?|flows?)|cross[- ]border (?:capital|payments?|settlement|investment|trade)|foreign (?:direct investment|ownership|investment access)|market access|trade agreement|interest rates?|(?:policy|benchmark|key) rates?|free zones?.{0,85}(?:mainland|onshore)|(?:DIFC|ADGM|financial firms).{0,85}(?:operate|business|settle).{0,45}(?:mainland|onshore|dirham))\b", re.I,
)


def editorial_keep(title, source=""):
    """Keep strategic statecraft and economic changes when a regulator is also named."""
    supervisory_source = FINANCIAL_SUPERVISOR.search(source)
    supervisory_title = FINANCIAL_SUPERVISOR.search(title) or re.search(r"\b(?:ADGM|DIFC)\b", title, re.I)
    if (supervisory_source or supervisory_title) and DISCIPLINARY_ACTION.search(title):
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
    r"watch|video|listen|podcast|quiz|timeline)\b[:\s]"
    r"|\b(?:what to know|all you need to know|everything (?:you need to|we) know|what we know(?: so far)?|explained)\s*[:?.]?\s*$"
    r"|^FirstFT\b|\bnewsletter\b|^(?:world )?news in brief\b|^(?:morning|evening|weekend|daily) (?:brief|briefing|edition)\b"
    r"|\b(?:unearthed|archaeolog\w*|excavat\w*|medieval|ancient (?:city|tomb|temple|church|site)|fossils?)\b"
    r"|\b(?:hanukkah|christmas (?:tree|market|lights?|eve)|diwali|candle[- ]lightings?)\b"
    r"|\b(?:flying taxis?|air taxis?)\b|\bmilitary spectacle\b",
    re.I)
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


def wire_noise(title, label=""):
    """True for a headline that is a feature rather than an event: explainers, profiles, obituaries, heritage,
    holiday pieces and newsletters. Question headlines are dropped too, except from analysis and official sources."""
    t = (title or "").strip()
    if not t:
        return True
    if WIRE_NOISE.search(t):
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


def report_tag(title, desc):
    if event_filler(title) and not CONFLICT_ACTOR.search(title):
        return "Other"  # hosting a conference is neither a negotiation nor a conflict
    return "Markets" if infrastructure_decision(title) else classify_scored(title, desc, TAGS, "Other")


# The terminal is English reader-facing. We do not machine-translate a headline:
# a translation can introduce an untraceable claim. Direct feeds are selected from
# English publishers; this guard rejects non-Latin-script titles that leak through
# an aggregator or a changed publisher feed.
NON_ENGLISH_SCRIPT = re.compile(r"[\u0400-\u052f\u0590-\u05ff\u0600-\u06ff\u0700-\u074f\u0780-\u07bf\u3040-\u30ff\u3400-\u9fff\ua000-\ua4cf\uac00-\ud7af]")
GENERIC_HEADLINE = re.compile(
    r"(?:(?:morning|evening|afternoon|daily|midday|news) (?:briefing|recap|roundup)|welcome|good morning|good evening|closing summary|latest updates|War on Gaza - War on Gaza|.* - Presidential Elections \d{4})[.!]?",
    re.I,
)
# Cheap title-only pre-filter. The real gate is relevance_keep(); this list is used by off_topic() for the
# offline fallback and is overridden by EXCEPTION terms. Every term is word-bounded so ordinary news words
# ("awarded", "filming", "sale of a stake", "discount rate") are not caught.
NOISE = re.compile(
    r"boat show|air ?show|\bfestivals?\b|celebrat\w*|fashion|recipe|football|soccer|cricket|tennis|\bgolf\b|basketball|\bFIBA\b|\bNBA\b|Gilas|halftime|playoffs|tournament|championship|World Cup qualifier|Formula 1|\bF1\b|Grand Prix|\bconcerts?\b|\bfilms?\b|\bmovies?\b|cinema|theatre review|^Review:|Sherlock Holmes|mahjong|luxury|\bvillas?\b|penthouse|restaurant|Black Friday|White Friday|\bsale\b(?! of)|\bdiscount(?:s|ed)?\b(?! rate)|wedding|horoscope|weather|lifestyle|celebrity|influencer|tourism campaign|perfume|real estate launch|property launch|lottery|raffle|black-point|safe driving|smoke-free|yacht|SailGP|sailing|regatta|Pro League|Premier League|Champions League|\bstriker\b|goalkeeper|entertainer|visits .{0,40}(show|exhibition|stand|pavilion)",
    re.I,
)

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
# Accidents and human-interest crime are dropped even though they contain "killed". No exception applies.
ACCIDENT = re.compile(
    r"road crash|car plunges|bus overturns|traffic accident|mauled|trampoline|mispronounced|kills (?:his|her) (?:wife|husband|daughter|son)|wife kills|mother kills|girl killed by father",
    re.I)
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
GLOBAL_ENERGY = re.compile(
    r"\b(oil (?:prices?|market|demand|supply|rises|falls|climbs|slips|dips|fluctuates|trades|little changed)|crude (?:prices?|oil|imports|buying|stocks|forecast)|Brent|OPEC\+?|global oil|oil surplus|tanker (?:rates|attacks|market)|shadow fleet|LNG (?:supply|market|prices?)|freedom of navigation)\b",
    re.I)
STRONG = re.compile(
    r"\b(war\b|wars\b|fighting|bomb\w*|ships? catch\w* fire|strikes?|struck|attack\w*|missile\w*|drones? (?:strike|attack|hit|struck)|intercept\w*|killed|kills|dead|casualt\w*|explosion\w*|blast|projectile|mine[sd]?\b|raid\w*|clash\w*|troops|military|navy|naval|airstrike\w*|shelling|ceasefire|truce|hostage\w*|nuclear|enrichment|IRGC|Hezbollah|Hamas|Houthi\w*|RSF|IDF|militia\w*|insurg\w*|coup|protest\w*|unrest|riot\w*|arrest\w*|detain\w*|spy\w*|espionage|cyber\w*|terror\w*|smuggl\w*|famine|starvation|displace\w*|humanitarian|aid (?:to|access|convoy)|blockade|sanction\w*|OFAC|OFSI|designat\w*|embargo|export controls?|asset freez\w*|sanctions?-bust\w*|evasion|seiz\w*|Hormuz|Red Sea|Bab el-Mandeb|Suez|UKMTO|tanker\w*|shipping|vessel\w*|maritime|freight|airspace|GPS jamming|evacuat\w*)\b",
    re.I)
MEDIUM = re.compile(
    r"\b(stocks?|shares|trading|price hike|LNG|production|T-bills?|treasury bills?|(?:debt|bond|sukuk|bill) auctions?|bond sale|sukuk|air defen[cs]es?|S-400|F-35|weapons|arms|aid\b|water security|bankruptcy|restructuring|oil|crude|Brent|OPEC\+?|natural gas|gas (?:field|output|exports|shortage|supply)|refiner\w*|fuel (?:prices?|shortage|subsid\w*)|pipeline|barrels?|bpd|petrochem\w*|central bank|interest rates?|rate (?:hike|cut)s?|base rate|basis points|bps\b|inflation|GDP|budget|fiscal|deficit|debt|Eurobond|IMF|World Bank|credit rating|downgrad\w*|upgrad\w*|Moody|Fitch|currency|devaluat\w*|reserves|sovereign|wealth fund|PIF|Mubadala|ADIA|ADQ|QIA|stock market|bourse|Tadawul|EGX|IPO|index|capital (?:flows?|controls?|markets?)|foreign (?:direct )?investment|FDI|foreign ownership|trade (?:deal|agreement|war|routes?|exchanges?)|tariff\w*|export\w*|subsid\w*|economy|economic|recession|federal law|new law|decree|regulat\w*|rules? for|licen[cs]\w* regime|free zones?|short selling|ETFs?|crypto|Bitcoin|digital assets?|DFSA|FSRA|SCA\b|CBUAE|SAMA|minister\w*|foreign minister|prime minister|president|crown prince|emir|king|cabinet|parliament|Knesset|election\w*|coalition|government|talks|negotiat\w*|envoy|mediat\w*|diplomat\w*|summit|Security Council|UN\b|United Nations|Arab League|condemn\w*|accord|treaty|pact|defen[cs]e|security|airline\w*|aviation|flights?)\b",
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
# Section-level noise on a publisher's own URL (Gulf News, Khaleej Times and others). Overridden by EXCEPTION.
PATH_DENY = re.compile(
    r"/(?:sport|sports|entertainment|celebrity|lifestyle|life-and-living|living-in-uae|best-buys|gn-focus|ask-gulf-news|your-money|kt-smart-buys|business/property|business/corporate-news|business/company-releases|business/retail|uae/education|uae/health|world/asia|world/court-crime|offbeat|horoscope|food|travel|property)(?:/|$)",
    re.I)
AHRAM_SUFFIX = re.compile(r"\s+-\s+[^-]{2,40}\s+-\s+(?:Egypt|World|Business|Region|Foreign Affairs|Al-Ahram Weekly)\s*$")


# Places and parties outside the region. A statement about them, or a conflict story set in them, is not MENA news
# unless the headline also carries a regional subject (a conflict actor, the oil market or a shipping locus).
# Nationality adjectives for Indian, Chinese and similar crews stay out: a tanker with an Indian crew is a Gulf story.
EXTRA_REGIONAL = re.compile(
    r"\b(Pakistan\w*|Afghan\w*|Kabul|Islamabad|Karachi|Lahore|Peshawar|Taliban|India|Delhi|Mumbai|Kashmir|Bangladesh\w*|Sri Lanka\w*|"
    r"Nepal\w*|Myanmar|Ukrain\w*|Kyiv|Kiev|Zelensk\w*|Russia\w*|Moscow|Kremlin|Putin|Belarus\w*|China|Beijing|Taiwan\w*|Japan|"
    r"Tokyo|North Korea|South Korea|Seoul|Philippines|Venezuela\w*|Colombia\w*|Mexico|Nigeria\w*|Congo|Haiti|Cuba)\b", re.I)
REGIONAL_SUBJECT = re.compile(
    r"\b(Iran\w*|Tehran|Israel\w*|Gaza|West Bank|Palestin\w*|Syria\w*|Iraq\w*|Leban\w*|Hezbollah|Yemen\w*|Houthi\w*|Sudan\w*|Libya\w*|"
    r"Somali\w*|Hamas|IRGC|Kurd\w*|Hormuz|Red Sea|UNRWA|UNIFIL|Netanyahu|Khamenei|Araghchi|Fujairah|Ras Laffan|Musandam|"
    r"Jebel Ali|Gulf of Oman|Persian Gulf|Arabian Gulf|Bab el-Mandeb|Suez|UKMTO|CENTCOM|OPEC\+?|Brent|oil|crude|LNG|Aramco|ADNOC|"
    r"QatarEnergy|Eisenkot|Pezeshkian|Sharaa|Middle East|Mideast)\b", re.I)
# Statements of sympathy or protest. These need the narrow REGIONAL_SUBJECT above to stay: a Gulf state condemning
# something elsewhere is not regional news just because the speaker is regional.
EXTRA_TRIGGER = re.compile(
    r"\b(?:condemns?|condemned|denounces?|deplores?|condolences|solidarity|mourns?|expresses? (?:concern|support)|prisoners?\s+(?:swap|exchange)\w*|"
    r"(?:swap|exchange)\w*\s+(?:\w+\s+){0,2}prisoners)\b",
    re.I)
# A conference or sporting event a state will host years from now is not a negotiation or a conflict.
# Only "to host / will host / hosting <event> ... <year>": "Trump hosts Saudi minister on the sidelines of G20" is news.
EVENT_FILLER = re.compile(
    r"\b(?:to|will|set to|selected to|chosen to|bids? to|wins? (?:bid|right) to)\s+host\w*\b|\bhosting\b", re.I)
EVENT_NAME = re.compile(
    r"\b(?:G-?20|G-?7|Expo|World Cup|Olympics?|Asian Games|Games|Grand Prix|COP ?\d*|Davos|Web Summit|GITEX)\b", re.I)
EVENT_YEAR = re.compile(r"\b20[2-9]\d\b")


def event_filler(title):
    for m in EVENT_FILLER.finditer(title):
        ev = EVENT_NAME.search(title, m.end())
        if ev and ev.start() - m.end() <= 50:
            yr = EVENT_YEAR.search(title, ev.end())
            if yr and yr.start() - ev.end() <= 60:
                return True
    return False
# Government or political terms: a photo gallery of a new government is still a political story.
GOVERNMENT_TERM = re.compile(
    r"\b(?:prime ministers?|ministers?|governments?|cabinet|parliament|knesset|president|elections?|coalition|sworn in|"
    r"vote|talks|summit|sidelines|sanctions?|ceasefire|truce|treaty|envoy|diplomat\w*)\b", re.I)
# Awards, culture and photo roundups.
CULTURE_NOISE = re.compile(
    r"\b(?:photos? of the (?:day|week)|pictures? of the (?:day|week)|in (?:pictures|photos)|Oscars?|Academy Awards?|Golden Globes?|"
    r"Grammys?|BAFTAs?|Emmys?|Cannes|Sundance|Venice Film|box office|(?:film|music|book|art) (?:festival|prize|award)s?|parkour)\b", re.I)
# An expat or a named-nationality private person in a personal-interest story (found dead, wins a raffle).
HUMAN_INTEREST_PERSON = re.compile(
    r"\b(?:expats?|expatriates?|(?:Indian|Filipino|Pakistani|Bangladeshi|Nepali|Nepalese|Sri Lankan|Kenyan|Ugandan|Ethiopian|"
    r"British|Irish|American|Canadian|Australian|Russian)\s+(?:nurse|teacher|man|woman|girl|boy|student|tourist|driver|worker|"
    r"housemaid|maid|doctor|engineer|national|couple|family))\b", re.I)
HUMAN_INTEREST_EVENT = re.compile(
    r"\b(?:found dead|dies|died|dead|death|wins?|won|jackpot|crowned|stranded|reunited|celebrates?|fined|jailed|"
    r"goes missing|missing|rescued)\b", re.I)


# South Sudan is not part of the monitored region: Sudans Post and other outlets cover Juba politics, which the
# "Sudan" anchors would otherwise pass as the Sudan theatre.
SOUTH_SUDAN = re.compile(r"\b(?:south sudan\w*|Juba|SPLM(?:-IO)?|SPLA(?:-IO)?|Kiir|Machar)\b", re.I)


def non_regional_reason(title):
    """Why a headline is not MENA news even though it names a Gulf or regional state, or "" when it may stay."""
    exc = EXCEPTION.search(title)
    if not exc and not GOVERNMENT_TERM.search(title) and CULTURE_NOISE.search(title):
        return "culture"
    if not exc and HUMAN_INTEREST_PERSON.search(title) and HUMAN_INTEREST_EVENT.search(title):
        return "human_interest"
    if event_filler(title) and not CONFLICT_ACTOR.search(title):
        return "event_filler"
    if SOUTH_SUDAN.search(title):
        rest = SOUTH_SUDAN.sub(" ", title)
        if not (STATE_ANCHOR.search(rest) or CITY_ANCHOR.search(rest) or GLOBAL_ENERGY.search(rest)):
            return "south_sudan"
    if EXTRA_REGIONAL.search(title):
        if EXTRA_TRIGGER.search(title) and not REGIONAL_SUBJECT.search(title):
            return "extra_regional"
        # A conflict word alone only drops the story when no Gulf or regional anchor (state, city, leader) is named.
        if (STRONG.search(title)
                and not (REGIONAL_SUBJECT.search(title) or STATE_ANCHOR.search(title) or CITY_ANCHOR.search(title))):
            return "extra_regional"
    return ""


def _title_score(title, summary=""):
    s = 0
    if STRONG.search(title):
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
    if GENERIC_HEADLINE.fullmatch(t):
        return False, "generic"
    if ACCIDENT.search(t):
        return False, "accident"
    reason = non_regional_reason(t)
    if reason:
        return False, reason
    exc = bool(EXCEPTION.search(t))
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
    if city and not state:
        sc -= 2  # a Gulf city name alone is not relevance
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


def fetch(url, timeout=25):
    """Download a feed or page: public http(s) hosts only (also across redirects), size capped before and after decompression."""
    return fetch_bytes(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip, deflate",
                                     "Accept-Language": "en-US,en;q=0.9"}, timeout=timeout)


def tag(e):
    return e.split("}", 1)[-1]


def feed_snippet(title, *fields):
    """World Monitor digest contract, kept separate from the evidence path."""
    def plain(raw):
        text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", raw or "", flags=re.S)
        return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(text)).split())
    best = max(map(plain, fields), key=len, default="")
    if len(best) < 40 or best.casefold() == plain(title).casefold():
        return ""
    return best[:400]


def repair_feed(data):
    """Parse a feed whose tail is broken (a truncated body or an unclosed CDATA section, as Khaleej Times sends) by
    cutting it back to the last item that parses and closing the document. Raises ParseError when nothing is left."""
    raw = bytes(data) if isinstance(data, (bytes, bytearray)) else str(data).encode("utf8")
    for closing, end, tail in ((b"</item>", b"</item>", b"</channel></rss>"), (b"</entry>", b"</entry>", b"</feed>")):
        cuts = [m.end() for m in re.finditer(re.escape(closing), raw)]
        for cut in reversed(cuts[-60:]):
            try:
                return ET.fromstring(raw[:cut] + tail)
            except ET.ParseError:
                continue
    raise ET.ParseError("feed is not well formed and cannot be cut back to a complete item")


def parse(data):
    head = data[:4096].lower() if isinstance(data, (bytes, bytearray)) else str(data)[:4096].lower().encode()
    if b"<!doctype" in head or b"<!entity" in head:
        raise ValueError("DTD and entity declarations are not accepted in feeds")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        root = repair_feed(data)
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
        d["snippet"] = feed_snippet(d.get("title"), d.get("desc"), d.get("content"))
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


# Publisher furniture that is not a summary: video timestamps, newsletter blurbs, sign-up prompts.
JUNK_SUMMARY = re.compile(
    r"^source:\s.{0,60}\b\d{1,2}:\d{2}\s*$|\bnewsletter\b|^also in today|\bsign up\b|\bget caught up\b|\bsubscribe\b|"
    r"\bclick here\b|^read more\b|^(?:watch|listen)\b|\ball rights reserved\b|^\W*$", re.I)


def usable_summary(text, title=""):
    """Return the summary only when it adds something: not junk, at least six words, and not just the headline again."""
    s = (text or "").strip()
    if not s or JUNK_SUMMARY.search(s) or len(s.split()) < 6:
        return ""
    words, head = title_tokens(s), title_tokens(title or "")
    if words and head and len(words - head) < 3:
        return ""
    return s


def clean_summary(raw, title, n=300):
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
    s = FEED_BOILERPLATE.sub(" ", s).strip()
    return usable_summary(clean(s, n, ellipsis=True), title)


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


GN_SUFFIX = " (via Google News)"


def outlet(source):
    """The newsroom behind a source label: Google News suffix removed and spelling variants folded, so
    "BBC News" and "BBC (via Google News)" are one outlet."""
    s = str(source or "")
    return norm_src(s[:-len(GN_SUFFIX)] if s.endswith(GN_SUFFIX) else s)


# Google News decorates a publisher's headline with a leading country or topic ("Lebanon: ...") and trailing
# section and outlet crumbs ("... - Region - World"). They are not part of the story and must not decide whether
# two reports are the same article.
GN_PREFIX = re.compile(r"^[A-Z][\w.'\u2019 ]{1,24}:\s+(?=\S+(?:\s+\S+){3,})")
GN_CRUMB = re.compile(r"\s+[-\u2013\u2014|]\s+[^-\u2013\u2014|]{2,32}$")


def headline_core(title):
    """The headline as the publisher wrote it: Google News country prefix and trailing section crumbs removed."""
    t = str(title or "").strip()
    t = GN_PREFIX.sub("", t)
    for _ in range(3):
        stripped = GN_CRUMB.sub("", t)
        # Keep a dash that is part of the sentence: the head must still read as a headline of its own.
        if stripped == t or len(stripped.split()) < 4 or len(t) - len(stripped) > 34:
            break
        t = stripped
    return t.strip()


@lru_cache(maxsize=4096)
def core_tokens(title):
    return title_tokens(headline_core(title))


# Google News throttles by request rate, and one run issues a few dozen searches. Priority searches go first so a
# rate limit cuts the tail, not the Red Sea and oil searches; requests are spaced out; and slow or low-value searches
# run on a longer cadence than the 15-minute workflow (matched by URL fragment, minutes between successful reads).
GN_FIRST = ("UKMTO", "OPEC%2B")
GN_CADENCE = (
    ("site:imf.org", 240), ("site:crisisgroup.org", 180), ("site:breakingdefense.com", 90), ("site:mees.com", 120),
    ("site:argusmedia.com", 60), ("PIF+OR+Mubadala", 60), ("site:972mag.com", 60),
    ("site:wam.ae", 60), ("site:moroccoworldnews.com", 60), ("site:zawya.com", 30), ("site:lloydslist.com", 30),
    ("Tadawul+OR", 30), ("site:arabianbusiness.com", 30), ("site:france24.com", 30), ("sanctioned+OR+designated", 30),
    ("site:reliefweb.int", 60), ("site:sudantribune.com", 30), ("alarabiya.net", 30),
)
GN_SPACING = 1.5  # seconds between Google News requests, shared by the two aggregator workers


class Pacer:
    """Hands out request slots at least `spacing` seconds apart across threads."""

    def __init__(self, spacing):
        self.spacing, self.at, self.lock = spacing, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.at)
            self.at = slot + self.spacing
        if slot > now:
            time.sleep(slot - now)


GN_PACER = Pacer(GN_SPACING)


def cadence_minutes(f):
    """Minutes a healthy feed rests between reads; 0 means every run."""
    return next((minutes for part, minutes in GN_CADENCE if part in f[1]), 0)


def gn_priority(f):
    return 0 if any(part in f[1] for part in GN_FIRST) else 2 if cadence_minutes(f) else 1


def cadence_resting(health, now):
    """Healthy feeds resting between reads at the start of a run. They are not failures and not part of the
    run's coverage denominator."""
    count = 0
    for f in FEEDS:
        h = health.get(feed_key(f)) or {}
        nxt = to_utc(h.get("next"))
        count += bool(cadence_minutes(f) and not h.get("fails") and nxt and nxt > now)
    return count


def feed_key(f):
    return hashlib.sha1(f[1].encode()).hexdigest()[:12]


def due(f, health, now):
    """A feed that keeps failing is rested with exponential backoff (15 min, 30, 60 ... up to 6 h),
    so one dead source cannot slow every run. It is retried automatically when its rest ends."""
    h = health.get(feed_key(f)) or {}
    nxt = to_utc(h.get("next"))
    return not nxt or nxt <= now


def note_health(f, health, now, ok, error=""):
    k = feed_key(f)
    h = health.get(k) or {}
    h["name"] = f[0] if f[0] != "GN" else "Google News: " + re.sub(r"%[0-9A-F]{2}|\+", " ", f[1].split("q=", 1)[-1])[:70].strip()
    if ok:
        rest = cadence_minutes(f)
        h.update({"fails": 0, "lastOk": iso(now), "next": iso(now + timedelta(minutes=rest)) if rest else None, "error": ""})
    else:
        fails = int(h.get("fails") or 0) + 1
        rest = 0 if fails < 2 else min(15 * 2 ** (fails - 2), 360)
        h.update({"fails": fails, "error": error[:120], "next": iso(now + timedelta(minutes=rest)) if rest else None})
    health[k] = h


def get(f, cache=None):
    """Use a short-lived publisher validator. On 304 merge() rechecks the retained rows."""
    cache = cache if cache is not None else {}
    headers = {"User-Agent": UA, "Accept-Encoding": "gzip, deflate", "Accept-Language": "en-US,en;q=0.9"}
    for header in ("ETag", "Last-Modified"):
        value = cache.get(header)
        if value and re.fullmatch(r"[ -~]{1,160}", value):
            headers["If-None-Match" if header == "ETag" else "If-Modified-Since"] = value
    if f[0] == "GN":
        GN_PACER.wait()
    try:
        try:
            response = open_url(urllib.request.Request(f[1], headers=headers), timeout=15)
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 304 and ("If-None-Match" in headers or "If-Modified-Since" in headers):
                cache["unchanged"] = True
                return f, [], ""
            raise
        with response:
            body = bounded_decompress(read_capped(response, MAX_BODY_BYTES),
                                      response.headers.get("Content-Encoding", "").lower())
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
        print("feed failed:", f[0], f[1][:60], repr(e)[:80], file=sys.stderr)
        return f, None, repr(e)


def gn_label(src_base):
    return ("official" if src_base in OFFICIAL else "state" if src_base in STATE
            else "partisan" if src_base in PARTISAN else "aggregator")


def direct_healthy(name, health):
    """True when every direct feed of this outlet worked on its last attempt."""
    rows = [health.get(feed_key(f)) or {} for f in FEEDS if f[0] == name]
    return bool(rows) and all(h.get("lastOk") and not h.get("fails") for h in rows)


def wanted(f, health, now):
    """A Google News fallback is skipped while the outlet's own feed is healthy."""
    stands_in_for = GN_FALLBACK.get(f[1])
    return due(f, health, now) and not (stands_in_for and direct_healthy(stands_in_for, health))


# Think-tank reports are indexed page by page ("A new security strategy for the Gulf | Conclusion").
REPORT_SECTION = re.compile(r"\s+\|\s+(?:summary|executive summary|introduction|conclusions?|recommendations|acknowledge?ments|"
                            r"about the authors?|endnotes|notes|references|bibliography|annex\w*|appendix\w*|foreword|methodology)\s*$", re.I)


SAME_ARTICLE = 0.5      # headline overlap at which a Google News copy is the direct item
SAME_ARTICLE_HOURS = 48


def prefer_direct(items, direct_ok):
    """A working section feed does not imply complete publisher coverage, so a Google News copy is dropped only
    when the outlet's own feed carries the same article: same newsroom (spelling variants folded) and a headline
    overlap of at least 0.5 once Google News prefixes and section crumbs are removed."""
    originals = defaultdict(list)
    ok = {outlet(name) for name in direct_ok}
    for x in items:
        if not x["source"].endswith(GN_SUFFIX) and outlet(x["source"]) in ok:
            originals[outlet(x["source"])].append((core_tokens(x["title"]), to_utc(x.get("t") or x.get("publishedAt"))))
    kept = []
    for x in items:
        copies = originals.get(outlet(x["source"])) if x["source"].endswith(GN_SUFFIX) else None
        if copies:
            toks, stamp = core_tokens(x["title"]), to_utc(x.get("t") or x.get("publishedAt"))
            if any(toks and other and len(toks & other) / len(toks | other) >= SAME_ARTICLE
                   and (not stamp or not when or abs((stamp - when).total_seconds()) <= SAME_ARTICLE_HOURS * 3600)
                   for other, when in copies):
                continue
        kept.append(x)
    return kept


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
    # This publisher emits legacy links even in its HTTPS feed.
    if source == "Yemen Online" and re.fullmatch(
            r"http://yemenonline\.info/[A-Za-z0-9%-]+/[0-9]+", entry.get("link") or ""):
        return dict(entry, link="https:" + entry["link"][5:],
                    title=(entry.get("title") or "").removeprefix("[").strip())
    return entry


def fetch_batch(active, caches, direct, aggregator):
    """Isolate the shared provider and consume results in stable catalog order. Google News searches run with at
    most the aggregator pool's workers, spaced apart, priority searches first."""
    tasks = {feed: direct.submit(get, feed, caches[feed]) for feed in active if feed[0] != "GN"}
    shared = sorted((feed for feed in active if feed[0] == "GN"), key=gn_priority)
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


def collect(now, health, background=None):
    """Read every feed. Explainers that leave the wire are added to `background` when a list is given."""
    items, reachable = [], 0
    direct_ok = set()
    active = [f for f in FEEDS if wanted(f, health, now)]
    deferred = 0
    with ThreadPoolExecutor(14) as direct, ThreadPoolExecutor(2) as aggregator:
        caches = {}
        for feed in active:
            prior = (health.get(feed_key(feed)) or {}).get("validator") or {}
            at = to_utc(prior.get("at"))
            caches[feed] = dict(prior) if at and timedelta(0) <= now - at < timedelta(hours=1) else {}
        for f, entries, error in fetch_batch(active, caches, direct, aggregator):
            if error == "provider-deferred":
                deferred += 1
                stats = health.setdefault(feed_key(f), {})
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
            if cache:
                cache.setdefault("at", iso(now))
                stats["validator"] = cache
            else:
                stats.pop("validator", None)
            if not stats["unchanged"]:
                stats["entries"] = len(entries or [])
            if entries is None:
                stats.update(status="failed", candidates=0, invalidDates=0)
                continue
            reachable += 1
            if name != "GN":
                direct_ok.add(name)
            open_query = name == "GN" and "site:" not in url
            keep = keep or (ANALYSIS_HOURS if label in ("analysis", "official") else KEEP_HOURS)
            cut = now - timedelta(hours=keep)
            if stats["unchanged"]:
                continue
            before, invalid = len(items), 0
            for it in entries:
                it = publisher_entry(name, it)
                d = to_utc(it.get("date"))
                if not d or d > now + PUBLICATION_SKEW:
                    invalid += 1
                    continue
                if d < cut:
                    continue
                title = clean(it.get("title"), 300)
                desc = report_summary(it.get("desc"), title, it.get("link", ""))
                src, lab, gr = name, label, grade
                if name == "GN":
                    raw_src = it.get("src") or (title.rsplit(" - ", 1)[-1] if " - " in title else "Google News")
                    if title.endswith(" - " + raw_src):
                        title = title[: -len(raw_src) - 3]
                    src_base = norm_src(raw_src)
                    if BLOCKED_SRC.search(src_base) or (open_query and src_base not in TRUSTED_OUTLETS):
                        continue
                    if site_bundle_stray(url, src_base):
                        continue
                    desc = ""
                    gr = RELIABLE.get(src_base, "C3")
                    lab = "analysis" if label == "analysis" else gn_label(src_base)
                    src = src_base + " (via Google News)"
                if not reader_safe_title(title) or not editorial_keep(title, src):
                    continue
                if wire_noise(title, lab):
                    if background is not None and wire_background(title, lab) and relevance_keep(title, src, it.get("link", ""), desc, lab):
                        background.append(background_row({"title": title, "source": src, "url": it.get("link", ""),
                                                          "publishedAt": iso(d), "theatre": classify_theatre(title, desc),
                                                          "tag": report_tag(title, desc)}))
                    continue
                # The title must name the region (or a global energy driver) and clear the topic score.
                if not relevance_keep(title, src, it.get("link", ""), desc, lab):
                    continue
                tg = report_tag(title, desc)
                if tg == "Other" and outlet(src) in TOPIC_REQUIRED:
                    continue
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
                    **({"snippet": it["snippet"]} if name != "GN" and it.get("snippet")
                       and not LIVE_COVERAGE_PATH.search(urlsplit(it.get("link", "")).path) else {}),
                    "grade": gr or "C3",
                    "alsoReportedBy": [],
                    "reportingOrigin": reporting_origin(src, it.get("desc") or ""),
                    "auto": True,
                    **({"contentOnly": True} if it.get("contentOnly") else {}),
                    **({"gnSite": True} if name == "GN" and not open_query else {}),
                    **({"keepHours": keep} if keep != KEEP_HOURS else {}),
                })
            stats["candidates"] = len(items) - before
            stats["invalidDates"] = invalid
            stats["status"] = ("empty" if not entries else "all-undated" if invalid == len(entries)
                               else "partial-undated" if invalid else "filtered" if not stats["candidates"] else "ok")
            if stats["status"] in {"all-undated", "partial-undated"}:
                stats.pop("validator", None)
    return prefer_direct(items, direct_ok), reachable, len(active) - deferred


STOP = set("""a an the and or of to in on for with by at from as is are was were be been has have had will would
could should may might after before over under into about amid says said say new its it this that than more
than also not no up out off how why what who when where which while report reports reported""".split())


@lru_cache(maxsize=4096)
def title_tokens(title):
    words = re.findall(r"[a-z0-9]+", title.lower().replace("'s ", " "))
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
    "wam.ae": {"WAM", "Emirates News Agency"}, "spa.gov.sa": {"Saudi Press Agency"}, "qna.org.qa": {"QNA"},
    "kuna.net.kw": {"KUNA"}, "reliefweb.int": {"ReliefWeb"},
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


def group_stories(items, window_hours=36):
    """Group reports of the same event under one story id. The strongest report lists the other outlets
    under alsoReportedBy. Copies from the same outlet (repeats, or a Google News mirror of an article we
    already have directly) are dropped; every other outlet's report is kept intact."""
    gn = GN_SUFFIX
    stories, out = [], []
    index = defaultdict(int)
    newest_first = sorted(items, key=lambda item: item["t"], reverse=True)
    for x in sorted(newest_first, key=grade_rank):
        # A Google News copy is grouped on the publisher's own headline, without Google's prefix and crumbs.
        ctoks = core_tokens(x["title"])
        toks, t = (ctoks if x["source"].endswith(gn) else title_tokens(x["title"])), to_utc(x["t"])
        base = outlet(x["source"])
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
            lead_base = outlet(lead["source"])
            # Only true copies are folded: the same outlet twice, or its Google News mirror. Other outlets'
            # reports stay as separate articles so the event view can count them as evidence.
            dup = any(b == base and (len(toks & m) / len(toks | m) >= 0.75 or
                                     (src.endswith(gn) != x["source"].endswith(gn)
                                      and max(len(toks & m) / len(toks | m), len(ctoks & cm) / len(ctoks | cm)) >= SAME_ARTICLE))
                      for m, cm, b, src in zip(story["toks"], story["ctoks"], story["bases"], story["sources"]))
            also = lead.setdefault("alsoReportedBy", [])
            if base != lead_base and base not in also:
                also.append(base)
            if dup:
                continue
            x["story"] = lead["story"]
            x["alsoReportedBy"] = [s for s in x.get("alsoReportedBy", []) if s != base]
            for word in toks:
                index[word] |= 1 << story["pos"]
            story["titles"].append(x["title"])
            story["toks"].append(toks); story["ctoks"].append(ctoks)
            story["bases"].append(base); story["sources"].append(x["source"])
            out.append(x)
            continue
        x["story"] = hashlib.sha1(canonical_url(x.get("url", "")).encode()).hexdigest()[:10]
        for word in toks:
            index[word] |= 1 << len(stories)
        stories.append({"pos": len(stories), "titles": [x["title"]], "lead": x, "t": t, "toks": [toks], "ctoks": [ctoks],
                        "bases": [base], "sources": [x["source"]]})
        out.append(x)
    sizes = {}
    for x in out:
        sizes[x["story"]] = sizes.get(x["story"], 0) + 1
    for x in out:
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
    name = source.replace(" (via Google News)", "")
    if name in {"AP News", "Associated Press"}:
        return "Associated Press"
    for wire in ("Reuters", "Associated Press", "AFP"):
        # A credit in the lead signals syndication. A later quote of another outlet
        # does not establish which newsroom produced the story.
        if name == wire or re.search(r"\(" + wire + r"\)\s*[-–—]|^\s*(?:by )?" + wire + r"\b", clean(desc, 240), re.I):
            return wire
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


def merge(new, old, now, reviews=None, blocked=()):
    byurl = {}
    seen_urls = {canonical_url(row.get("url")): row for row in old}
    for raw in old + new:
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
        previous = seen_urls.get(url)
        x["firstSeenAt"] = (previous or {}).get("firstSeenAt") or raw.get("firstSeenAt") or iso(now)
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
        byurl[url] = x
    # Keep each article intact. The event view can group reports without
    # overwriting publication dates or discarding the original URLs.
    # Reconcile retained aggregator copies with newly arrived originals as well.
    originals = {x["source"] for x in byurl.values() if not x["source"].endswith(" (via Google News)")}
    out = group_stories(prefer_direct(list(byurl.values()), originals))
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
        # Limit high-volume state feeds so they cannot crowd out local reporting.
        if per[k] <= (8 if x.get("label") == "state" else PER_SOURCE):
            capped.append(x)
    # A busy news cycle can otherwise evict every article from a lower-volume
    # regional publisher. Redistribute at most 5% of slots in round-robin
    # order, up to five reports per outlet. Keep current review anchors and
    # the same age limits. Never displace a publisher's sole direct report.
    if len(capped) > MAX_ITEMS:
        selected = capped[:MAX_ITEMS]
        def local(row):
            return row.get("label") == "regional" and not row["source"].endswith(" (via Google News)")

        counts = defaultdict(int)
        for row in selected:
            if local(row):
                counts[row["source"]] += 1
        reserve = []
        for row in capped[MAX_ITEMS:]:
            if local(row) and counts[row["source"]] < 5:
                reserve.append((counts[row["source"]], row))
                counts[row["source"]] += 1
        replacements = iter(row for _, row in sorted(reserve, key=lambda pair: pair[0])[:max(1, MAX_ITEMS // 20)])
        first = {}
        for i, row in enumerate(selected):
            if not row["source"].endswith(" (via Google News)"):
                first.setdefault(row["source"], i)
        for i in reversed(range(len(selected))):
            row = selected[i]
            if i == first.get(row["source"]) or (reviews and reviewed(row)):
                continue
            replacement = next(replacements, None)
            if replacement is None:
                break
            selected[i] = replacement
        capped = selected
    return sorted(capped[:MAX_ITEMS] + slow, key=lambda x: x["t"], reverse=True)


# ---------------------------------------------------------------------------------------------------------------
# Wire intelligence: country and entity tagging, severity, source type, event clustering (additive, optional fields).
# ---------------------------------------------------------------------------------------------------------------
GAZETTEER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gazetteer.json")
MAX_EVENTS = 60
MAX_COUNTRIES = 6
# Gulf states are principals in most regional stories, but only about one feed item in six names one.
# Events that involve a GCC state rank a little higher. This is a ranking nudge only: it never admits an item,
# so the relevance filter and the source grades are unchanged.
GCC_STATES = frozenset({"AE", "SA", "QA", "KW", "OM", "BH"})
GCC_RANK_FACTOR = 1.15
# The terminal's readers follow what moves Gulf and MENA risk and markets: deal teams, risk analysts, energy and
# shipping desks. An event is "material" for them when it is one of the kinds below and is well sourced. Material
# events rank higher on Today and are listed in "What changed". Like the GCC nudge, this never admits an item.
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
    if sev >= 4 and (theatre in {"hormuz", "redsea", "opec"} or tag_ in {"Shipping", "Energy"}) and (
            lead is None or ENERGY_OR_SHIPPING.search(titles[0]) or kinetic):
        return "shipping-energy"
    if tag_ == "Sanctions" and sev >= 3 and (gcc or "IR" in countries) and any(
            DESIGNATION.search(t) and not FORWARD_LOOKING.search(t) for t in titles):
        return "sanctions"
    return None


GULF_THEATRES = {"gulf", "hormuz", "redsea", "opec"}


def touches_gulf(kind, countries, theatre, profile=None):
    """True when a material event lands on the Gulf itself: a GCC state, Gulf waters and energy, or a rate decision
    that sets Gulf funding costs. Today leads with the best such event."""
    if kind == "rate-decision":
        return (profile or {}).get("subject") in GCC_STATES | {"US"}
    return bool(GCC_STATES.intersection(countries)) or theatre in GULF_THEATRES


EXPOSURE_FACTOR = {"gulf-direct": 1.35, "gulf-transmission": 1.15, "regional": 1.0}


ENERGY_OR_SHIPPING = re.compile(r"\b(?:oil|crude|Brent|LNG|gas field|refiner\w*|pipelines?|tankers?|shipping|vessels?|freight|OPEC\+?)\b", re.I)


def exposure_of(countries, theatre, tag_, assigned=True, title=""):
    """How directly a story touches the Gulf: gulf-direct (GCC territory, waters or assets), gulf-transmission
    (oil, shipping, Iran, the Red Sea route) or regional. An unmatched story's Gulf fallback theatre does not count."""
    if GCC_STATES.intersection(countries or ()) or (assigned and theatre in {"gulf", "hormuz"}):
        return "gulf-direct"
    if (assigned and theatre in {"redsea", "opec", "iran"}) or tag_ in {"Energy", "Shipping"} or "IR" in (countries or ()) \
            or ENERGY_OR_SHIPPING.search(title or ""):
        return "gulf-transmission"
    return "regional"


# A headline that reports what someone said establishes the statement, not the underlying incident.
ATTRIBUTION_VERB = r"(?:says?|said|claims?|claimed|alleges?|alleged|accuses?|accused|blames?|blamed|reports?|reported|confirms?|confirmed|denies|denied)"
TRAILING_SPEAKER = re.compile(r"[,:]\s*([^,;:]{2,40}?)\s+" + ATTRIBUTION_VERB + r"\s*$", re.I)
TRAILING_SAYS = re.compile(r"[,:]\s*(?:says?|said)\s+(?:a |an |the |new )?([^,;:]{2,40}?)\s*$", re.I)
ACCORDING_TO = re.compile(r"\baccording to (?:the )?([A-Z][^,;:.]{1,40}?)(?=\s*(?:[,;:.]|$))")
LEADING_VERB = re.compile(r"^" + ATTRIBUTION_VERB + r"$", re.I)
# "Gaza storm claims more lives" and "UK-led Delegation Report Urges" use the verb's letters for something else.
NOT_ATTRIBUTION = re.compile(r"^claims?\s+(?:\S+\s+){0,2}li(?:ves|fe)\b|^Reports?\b", re.I)
SPEAKER_JOINERS = {"of", "the", "and", "al", "el", "for"}
UNNAMED_SPEAKERS = {"sources": "Unnamed sources", "source": "An unnamed source", "officials": "Unnamed officials",
                    "diplomats": "Unnamed diplomats", "reports": "Media reports", "report": "A media report",
                    "media": "Media reports"}


def _speaker(text):
    text = re.sub(r"\s+", " ", (text or "").strip(" '\"‘’“”"))
    if not text or len(text) > 40 or re.search(r"\d", text) or re.search(r"\b" + ATTRIBUTION_VERB + r"\b", text, re.I) \
            or REACTION.search(text):
        return ""
    return UNNAMED_SPEAKERS.get(text.casefold(), text)


def attributed_speaker(title):
    """The party a headline attributes its claim to ("Iran Says 2 Oil Tankers Hit Mines" -> "Iran"), or ""."""
    title = re.sub(r"\s+", " ", title or "").strip()
    if not title:
        return ""
    for pattern in (TRAILING_SAYS, TRAILING_SPEAKER):
        m = pattern.search(title)
        # A quoted tail ("..., says 'willing to work together'") is the statement, not the speaker.
        if m and not re.match(r"['\"‘’“”]", m.group(1)) and (who := _speaker(m.group(1))):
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


def evidence_of(members, lead, newsrooms):
    """Plain-language evidence for readers: Confirmed (two or more independent newsrooms including a reliable
    non-partisan one, or an official source), Attributed (the lead reports what a named party says, so only the
    statement is established), Claimed (the lead is a claim, or only partisan or state media carry it) or Reported.
    "confirmers" names who stands behind the status; "outlets" and "origins" keep the coverage counts apart: many
    outlets can carry one newsroom's report, and only identified reporting origins count as independent.
    The A-F grades stay internal; they still decide leads and theatre levels."""
    gn = " (via Google News)"
    credible = [m for m in members if m.get("label") not in {"partisan", "state"}]
    official = any(m.get("label") == "official" for m in members)
    reliable = any(str(m.get("grade") or "")[:1] in {"A", "B"} for m in credible)
    speaker = "" if official else attributed_speaker(lead.get("title", ""))
    if not credible or CLAIM.search(lead.get("title", "")):
        status = "claimed"
    elif re.search(r"\b(?:reportedly|purportedly|allegedly|unconfirmed)\b", lead.get("title", ""), re.I):
        status = "reported"
    elif official or (newsrooms >= 2 and reliable):
        status = "attributed" if speaker else "confirmed"
    else:
        status = "reported"

    def newsroom(row):
        name = (row.get("source") or "").replace(gn, "")
        return row.get("reportingOrigin") or reporting_origin(row.get("source") or "", row.get("summary", "")) or name

    confirmers = []
    pool = [m for m in members if m.get("label") == "official"] if official else (credible or members)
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


def tag_geo(title, summary="", gaz=None):
    """Countries (ISO2) and entities named in a headline and summary. Title mentions rank first."""
    gaz = gaz or load_gazetteer()
    if gaz is None:
        return [], []
    score, order = {}, 0
    ents = {}
    for text, w in ((title or "", 0), (summary or "", 1)):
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
    r"\b(?:den(?:y|ies|ied)|rejects?|dismiss(?:es|ed)?|refutes?|vows?|vowed|pledges?|warns?|warned|threatens?|threatened|"
    r"urges?|calls? (?:for|on)|demands?)\b", re.I)
COMPLETED_ACT = re.compile(
    r"\b(?:after|following)\s+(?:\w+\s+){0,3}(?:hitting|striking|attacking|attacks?|strikes?|bombing|shelling|downing|killing)\b", re.I)
CLAIM = re.compile(r"\b(?:claims?|claimed|alleges?|alleged|purportedly|accus(?:es|ed|ing|e)|accusations?)\b", re.I)
# Deaths from an accident, a disaster or a disease are a humanitarian story, not a security event, and stay at 3 or below.
DISASTER = re.compile(r"\b(?:crash(?:es|ed)?|poisoning|floods?|flooding|earthquake|quake|landslide|storm|fire breaks out|blaze|collapse[sd]?|drown\w*|stampede|road accident|traffic accident|outbreak|cholera|epidemic|heatwave)\b", re.I)
RETROSPECTIVE = re.compile(r"\b(?:grill\w*|hearing|inquiry|probe into|review into|anniversary|lawsuit|sues|sued|trial|sentenced|jailed|years? (?:in prison|for))\b", re.I)
# Investigations of past events, revenue and cost tallies, corporate deals and opinion quotes are context, not events.
INVESTIGATION = re.compile(r"\b(?:finds traces|investigation (?:finds|reveals)|traces of|evidence of)\b", re.I)
TALLY = re.compile(r"\b(?:cost|deprived|cut off|halted|lost)\b.{0,40}\b(?:revenue|sales|income|exports?)\b", re.I)
CORPORATE = re.compile(r"\b(?:sells?|sold|buys?|acquires?|acquisition|stake in|merger|IPO|listing|to manage|closes? (?:on |at )?(?:USD|US\$|\$|AED|SAR|QAR)\s?\d|\w+ fund\b)", re.I)
OPINION = re.compile(r"\b(?:must|should|needs? to) be\b.{0,80}\bsays\b|\bsays\b.{0,80}\b(?:must|should) be\b", re.I)
# Smuggling of goods is law enforcement; smuggling of weapons is a security story.
GOODS_SMUGGLING = re.compile(r"\bsmuggl\w*", re.I)
ARMS = re.compile(r"\b(?:weapons?|arms|missiles?|drones?|rockets?|explosives?|ammunition)\b", re.I)
# An attack on Gulf territory, waters or energy assets is the core risk for this site's readers.
GULF_TARGET = re.compile(
    r"\b(?:Saudi\w*|Riyadh|Jeddah|Jazan|Jizan|Yanbu|Abqaiq|Ras Tanura|Dhahran|UAE|Emirat\w*|Abu Dhabi|Dubai|Fujairah|Ruwais|"
    r"Qatar\w*|Doha|Ras Laffan|Kuwait\w*|Bahrain\w*|Manama|Oman\w*|Muscat|Duqm|Aramco|ADNOC|GCC|Gulf (?:states|shipping|waters))\b", re.I)


AS_CLAUSE = re.compile(
    r"\s*,?\s+as\s+(?!well as\b|many as\b|much as\b|part of\b|of\b|soon as\b|long as\b|far as\b|a result\b|expected\b|planned\b)"
    r"(?=(?:\S+\s+){2,}\S).*$", re.I)


def rule_level(text):
    for lv, rx in SEVERITY_RULES:
        if rx.search(text):
            return lv
    return 1


def severity_of(title, summary="", theatre="", label="", gr=""):
    """Rule-table severity 1-5 by consequence. The headline's main clause sets the level. Reactions (denials, vows,
    warnings) are capped at 2, unconfirmed claims at 3, goods smuggling at 2, retrospective pieces at 3, and
    commentary and think-tank pieces at 2. A strike on Gulf territory or Gulf energy assets is at least 4."""
    full = title or ""
    text = SUBORDINATE.sub("", full) or full
    # "Stocks decline as lower oil prices hit energy shares": an "as" clause is background when the main clause is an
    # event of its own. A main clause that matches no rule ("Eisenkot replaces Netanyahu as Israel PM") keeps it all.
    main = AS_CLAUSE.sub("", text)
    if main != text and len(main.split()) >= 3 and rule_level(main) >= 2:
        text = main
    level = rule_level(text)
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
    if CLAIM.search(text) and not casualty_count(text):
        level = min(level, 3)
    if retrospective_feature(full):
        level = min(level, 2)
    if RETROSPECTIVE.search(text):
        level = min(level, 3)
    if (INVESTIGATION.search(text) or TALLY.search(text)) and not casualty_count(text):
        level = min(level, 3)
    if (CORPORATE.search(text) or OPINION.search(text)) and not casualty_count(text):
        level = min(level, 2)
    if DISASTER.search(text) and not kinetic:
        level = min(level, 3)
    if GOODS_SMUGGLING.search(text) and not ARMS.search(text):
        level = min(level, 2)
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


def event_tokens(title):
    # Normalize only for event comparison. Preserve titles and story IDs.
    tokens = title_tokens(title)
    # Weapon designators (F-35, S-400) are entities that title_tokens drops as too short.
    tokens = tokens | {m.replace("-", "") for m in re.findall(r"\b[a-z]-?\d{2,3}\b", title.lower())}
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


SALIENT_DF = 3       # a term is rare when it appears in at most this many reports of the batch
SALIENT_THRESHOLD = 0.15
# Specific development words that identify one running story even when several outlets use them (a blockade,
# a disbandment). One of these plus two more shared words stands in for the second rare term.
TOPICAL_ACTIONS = frozenset("blockade disband dissolve impeach delist waiver offload".split())
PLAIN_WINDOW_HOURS = 30  # two untracked reports further apart than this are not one event
# Action words that make a shared rare term a development rather than a generic word. Kinetic terms count as well.
ACTION_STEMS = frozenset("""blockade disband dissolve sanction ceasefire truce seize seizure sink resign impeach annex
evacuate evacuation withdraw withdrawal deploy ban expel arrest detain execute assassinate hijack mutiny coup default
downgrade devalue strike attack missile drone tanker offload waiver delist acquisition acquire merger""".split())
# Region words, institutions and generic actors share too many unrelated stories to make a development.
SALIENT_COMMON = frozenset("strait hormuz iran saudi crown prince king president minister leaders leader national day talks meeting oil prices price fed rate rates hits message receives says".split())


def cluster_events(items, window_hours=48):
    """Assign eventKey to every item. Starts from the existing story groups and merges stories that report the
    same event in different words: IDF-weighted token overlap, within a time window, in the same theatre or country.
    A second pass joins clusters that the first pass split only because of the order it met the reports in."""
    kinetic = re.compile(r"\b" + KINETIC + r"\b", re.I)
    for x in items:
        x["_toks"] = event_tokens(x.get("title", ""))
        x["_ts"] = to_utc(x.get("t")) or datetime.now(timezone.utc)
        x["_kin"] = bool(kinetic.search(x.get("title", "")))
    idf = _idf_table(items)
    doc_freq = defaultdict(int)
    for x in items:
        for token in x["_toks"]:
            doc_freq[token] += 1

    def rare(token):
        return doc_freq[token] <= SALIENT_DF

    def proper_words(x):
        """Lower-cased tokens of the capitalised words in a headline plus the names in its entity tags."""
        words = re.findall(r"\b[A-Z][\w'-]+", x.get("title", ""))
        for name in x.get("entities") or []:
            words.extend(re.findall(r"\w+", name))
        return title_tokens(" ".join(words))

    for x in items:
        x["_proper"] = proper_words(x)

    def entity_or_action(token, x, m):
        return token in x["_proper"] or token in m["_proper"] or token in ACTION_STEMS or bool(kinetic.fullmatch(token))

    masses = {x["_toks"]: sum(map(idf.__getitem__, x["_toks"])) for x in items}
    places = {t for t in idf if GULF_TARGET.fullmatch(t) or CITY_ANCHOR.fullmatch(t)}

    def share_development(x, m):
        a, b = x.get("development"), m.get("development")
        return bool(a and b and (a["type"], a["subject"]) == (b["type"], b["subject"]))

    def similarity(x, m, strict=False):
        """How strongly two reports read as one event, or 0.0 when they don't. Strict ignores the actor-and-place
        bridges, which suit single reports but would let two neighbouring stories about one actor fuse."""
        # Only reports of one tracked development (a vote, a deal) are allowed the long window.
        if abs(m["_ts"] - x["_ts"]) > timedelta(hours=window_hours if share_development(x, m) else min(window_hours, PLAIN_WINDOW_HOURS)):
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
        same_place = set(x.get("countries") or []) & set(m.get("countries") or [])
        # Headlines that share two rare action or object terms (blockade, F-35) and a country read as one development
        # even when the rest of the wording differs ("Iran moves to challenge US blockade" / "Iran vows to break US
        # naval blockade"). The kinetic and incident checks below still apply.
        # The bridge also needs the same tag (or the same kinetic status) so an analysis piece and a strike report
        # that happen to share two rare words stay apart, and at least two rare terms that are entities or actions.
        salient = {t for t in distinctive - INCIDENT_COMMON - SALIENT_COMMON
                   if rare(t) and t not in places and entity_or_action(t, x, m)}
        topical = SALIENT_DF >= 0 and len(shared) >= 3 and any(
            t in TOPICAL_ACTIONS or re.fullmatch(r"[fsb]\d{2,3}", t) for t in shared)
        salient_bridge = ((len(salient) >= 2 or topical) and bool(same_place)
                          and (x.get("tag") == m.get("tag") or x["_kin"] == m["_kin"]))
        floor = (0.2 if strict else SALIENT_THRESHOLD) if salient_bridge else 0.24 if strict else 0.18
        if (not crew_match and sim < floor) or conflict(x["title"], m["title"]) or not compatible_incidents(x["_toks"], m["_toks"]):
            return 0.0
        if crew_match:
            return max(0.3, sim)
        same_actor = set(x.get("entities") or []) & set(m.get("entities") or [])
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
        if salient_bridge:
            threshold = min(threshold, 0.2 if strict else SALIENT_THRESHOLD)
        if sim >= threshold and len(distinctive) >= (1 if kinetic_bridge else 2):
            return sim
        return 0.0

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
    clusters = _join_split_clusters(clusters, similarity)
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
ROUNDUP_TITLE = re.compile(r";\s|\band other (?:middle east|mideast|regional|world|gulf) news\b|"
                           r"\bnews (?:roundup|round-up|wrap)\b|,\s*(?:and\s+)?more\s*$", re.I)


STORY_EVIDENCE_REPORTS = 10  # keep equal to ai_drafts.STORY_REPORTS; a test asserts both versions agree


def evidence_version(rows):
    """First 16 hex characters of SHA-256 over the sorted (url, title) pairs of the newest 10 reports. This is the
    same value ai_drafts.story_candidates puts in a story's evidenceVersion, so the front end can reject an AI story
    card whose evidence has since changed. ai_drafts imports this module, so the function is duplicated, not shared."""
    def title_of(row):
        text = re.sub(r"\s+", " ", str(row["title"] or "")).strip()
        text = text if len(text) <= 360 else ""
        return text or str(row["title"])[:360]
    rows = [r for r in rows if r.get("url") and r.get("title")]
    rows = sorted(rows, key=lambda r: r.get("t") or r.get("publishedAt") or "", reverse=True)[:STORY_EVIDENCE_REPORTS]
    return hashlib.sha256(json.dumps(sorted((r["url"], title_of(r)) for r in rows)).encode()).hexdigest()[:16]


def build_events(clusters, now, limit=MAX_EVENTS, candidates=()):
    """Top clusters by rank = severity x source diversity x recency x best grade."""
    gn = " (via Google News)"
    events = []
    clusters_by_key = {}
    for c in clusters:
        members = sorted(c["members"], key=lambda m: m["_ts"])
        eligible_leads = [m for m in members if digest_eligible(m)]
        lead = min(eligible_leads or members, key=lambda m: (bool(ROUNDUP_TITLE.search(m.get("title", ""))), grade_rank(m), m["_ts"]))
        profile = None
        if c["identity"]:
            # A weakly sourced claim cannot replace credible live coverage on Today.
            eligible = [row for row in members if str(row.get("grade") or "")[:1] in {"A", "B"}
                        and row.get("label") not in {"partisan", "state"}]
            profiled = [row for row in members if row.get("development")]
            tracked = min([row for row in eligible if row.get("development")] or profiled, key=lambda m: (
                -STAGE_RANK[m["development"]["stage"]], grade_rank(m), -m["_ts"].timestamp()
            ))
            # Plain reports joined to a tracked vote usually report its outcome ("Eisenkot replaces Netanyahu"),
            # so a profiled headline still at the pending stage must not lead the event over them.
            if len(profiled) == len(members) or tracked["development"]["stage"] == "reported-result":
                lead = tracked
            profile = lead.get("development")
        sources = []
        for m in sorted(members, key=grade_rank):
            s = (m.get("source") or "").replace(gn, "")
            if s and s not in sources:
                sources.append(s)
        # Severity comes from credible reporting: a partisan, state or commentary headline cannot set it alone.
        credible = [m for m in members if m.get("label") not in {"partisan", "state", "analysis"}] or members
        sev = max(int(m.get("severity") or 1) for m in credible)
        last = members[-1]["_ts"]
        age_h = max((now - last).total_seconds() / 3600, 0)
        best = min(("ABCDEF".find((m.get("grade") or "C3")[0]) if (m.get("grade") or "C")[0] in "ABCDEF" else 9) for m in members)
        grade_factor = {0: 1.2, 1: 1.0}.get(best, 0.85)
        # Keep all URLs for comparison. A reprint must never manufacture corroboration.
        families = independent_sources(sorted(members, key=grade_rank))
        diversity = len(families)
        weight = sev
        if profile and c["identity"]:
            origins = set(independent_sources(eligible))
            diversity = max(min(4, len(origins - {""})), diversity if len(members) > len(profiled) else 0)
            if diversity >= 2 and age_h < 18:
                floor = 4 if profile["stage"] == "reported-result" else 3.5
                weight = max(weight, floor if profile["type"] != "rate-decision" else floor - 1)
        score = weight * (1 + 0.5 * math.log2(min(5, diversity or 1))) * (0.5 ** (age_h / 24)) * grade_factor
        if not eligible_leads:
            score *= 0.35
        tally = lambda f: [k for k, _ in sorted(
            ((k, sum(1 for m in members for v in ([m.get(f)] if f in ("theatre", "tag") else (m.get(f) or [])) if v == k))
             for k in {v for m in members for v in ([m.get(f)] if f in ("theatre", "tag") else (m.get(f) or [])) if v}),
            key=lambda kv: (-kv[1], kv[0]))]
        countries = tally("countries")[:MAX_COUNTRIES]
        entities = tally("entities")[:MAX_ENTITIES]
        theatre = (tally("theatre") or [lead.get("theatre") or "gulf"])[0]
        tag_ = (tally("tag") or [lead.get("tag") or ""])[0]
        material = material_kind(members, countries, theatre, tag_, sev, profile, lead=lead)
        assigned = any(m.get("theatreAssigned", True) for m in members)
        exposure = exposure_of(countries, theatre, tag_, assigned, lead.get("title", ""))
        # Rate decisions are official and checkable, so a C grade local report is enough for them.
        if material and not (best <= (2 if material == "rate-decision" else 1) or diversity >= 2):
            material = None
        if material:
            score *= MATERIAL_RANK_FACTOR
        score *= EXPOSURE_FACTOR[exposure]
        mix = grade_mix(members)
        timeline = sorted({m["url"]: m for m in [lead, *members[-5:]]}.values(), key=lambda m: m["_ts"]) if profile or len(members) > 6 else members[:6]
        event = {
            "key": members[0]["eventKey"],
            "evidenceVersion": evidence_version(members),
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
            "size": len(members),
            "grades": mix,
            "gradeMix": " · ".join(f"{n}×{g}" for g, n in mix.items()),
            "sources": sources[:12],
            "items": [m["url"] for m in members][:20],
            "timeline": [{"t": m["t"], "source": m.get("source", "").replace(gn, ""), "grade": m.get("grade") or "C3",
                          "title": m.get("title", ""), "url": m.get("url", "")} for m in timeline],
            "score": round(score, 3),
            "exposure": exposure,
            "evidence": evidence_of(members, lead, diversity),
        }
        independent = independent_sources([m for m in sorted(members, key=grade_rank)
                                           if m.get("label") not in {"partisan", "state", "analysis"}])
        evidence = event["evidence"]
        evidence["independentCount"] = len(independent)
        if not evidence["official"]:
            evidence["confirmers"] = independent[:2]
            if evidence["status"] == "confirmed" and (len(independent) < 2 or not eligible_leads
                    or lead.get("label") in {"state", "partisan", "analysis"}):
                evidence["status"] = "reported"
        if profile and profile.get("stage") == "reported-result" and event["evidence"]["status"] == "confirmed":
            # The tracked development is what the reports establish: the vote or decision result itself.
            event["evidence"]["claim"] = "result"
        if material:
            event["material"] = {"kind": material, "label": MATERIAL_KINDS[material],
                                 "gulf": touches_gulf(material, countries, theatre, profile) and (assigned or bool(
                                     GCC_STATES.intersection(countries)) or material == "rate-decision")}
        if profile:
            event["development"] = {**profile, "title": TITLES[profile["type"]]}
            clusters_by_key[event["key"]] = members
        events.append(event)
    events.sort(key=lambda e: (-e["score"], e["first"]))
    for event in events[:limit]:
        if profile := event.get("development"):
            members = clusters_by_key[event["key"]]
            profile["paths"] = coverage(profile, members, candidates)
    return events[:limit]


def enrich(items, now, gaz=None):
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
        title_countries, _ = tag_geo(title, "", gaz)
        if profile := recognise(title, title_countries, x.get("label")):
            x["development"] = profile
        else:
            x.pop("development", None)
    clusters = cluster_events(items)
    events = build_events(clusters, now, candidates=items)
    for x in items:
        x.pop("_toks", None)
        x.pop("_ts", None)
        x.pop("_kin", None)
        x.pop("_proper", None)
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
            and all(news_url_allowed(r, holds) and reader_safe_title(r["title"])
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
    retained = {row.get("source") for row in old}
    for feed in FEEDS:
        name, _, label = feed[:3]
        if name == "GN" or label != "regional" or norm_src(name) in retained:
            continue
        status = health.get(feed_key(feed), {})
        if status.get("candidates", 0) and status.get("status") in {"ok", "partial-undated"}:
            status.pop("validator", None)


def refresh_headlines():
    try:
        with open(FEED_OUT, encoding="utf8") as f:
            previous = json.load(f)
    except (OSError, ValueError):
        previous = {}
    now = datetime.now(timezone.utc)
    old = previous.get("items", [])
    keys = {feed_key(f) for f in FEEDS}
    health = {k: v for k, v in (previous.get("health") or {}).items() if k in keys}
    holds = held_news_urls()
    if not old or holds or previous.get("curatedOnly"):
        for h in health.values():
            h.pop("validator", None)
    invalidate_missing_publishers(health, old)
    fresh_background = []
    # Feeds on a longer cadence are not failures while they rest, so they leave the coverage denominator.
    scheduled = len(FEEDS) - cadence_resting(health, now)
    new, reachable, attempted = collect(now, health, fresh_background)
    background = merge_background(fresh_background, previous.get("background") or [], now)
    allowed_old = [item for item in old if news_url_allowed(item, holds)]
    allowed_new = [item for item in new if news_url_allowed(item, holds)]
    # A failed or heavily degraded pass should not reset the wire's freshness clock.
    unusable = sum(h.get("lastOk") == iso(now) and h.get("status") in {"empty", "all-undated"}
                   for h in health.values())
    usable = max(0, reachable - unusable)
    healthy = attempted and usable * 2 >= attempted and usable * 4 >= scheduled
    checked = iso(datetime.now(timezone.utc))
    from reviewed_evidence import load_reviews, select_reviews
    try:
        reviews, blocked = select_reviews(load_reviews(), now, lambda source: news_url_allowed(source, holds), to_utc)
    except Exception as error:
        print(f"review registry unavailable: {type(error).__name__}", file=sys.stderr)
        reviews, blocked = None, set()
    candidate = tidy(collapse_report_sections(merge(allowed_new, allowed_old, now, reviews, blocked))) if reachable else []
    items, guard, coverage_status = protect_digest(previous, candidate, healthy, checked, holds, health)
    try:
        events = enrich(items, now)
    except Exception as e:
        print("enrich failed:", repr(e)[:120], file=sys.stderr)
        items, guard, coverage_status = protect_digest(previous, candidate, healthy, checked, holds, health, failed=True)
        events = [dict(event) for event in previous.get("events", [])] if items else []
    healthy = coverage_status["state"] == "fresh"
    deferred = sum(h.get("deferredAt") == iso(now) and h.get("status") == "deferred" for h in health.values())
    # Freshness and provider availability are independent. Report both and
    # keep the last successful collection clock for a usable partial build.
    coverage_status["partialSources"] = usable < scheduled
    coverage_status["providerDegraded"] = bool(deferred or usable * 5 < scheduled * 4)
    if healthy and coverage_status["providerDegraded"]:
        coverage_status["state"] = "partial"
    from news_evidence import SCHEMA, prepare, scoped_updates
    try:
        if reviews is None:
            raise ValueError("review registry unavailable")
        prepare(items, events, old, previous.get("events", []), checked, reviews, blocked)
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
    resting = sorted((h.get("name", k), h.get("next")) for k, h in health.items() if h.get("next") and h.get("fails"))
    unchanged = sum(h.get("unchanged", False) and h.get("lastOk") == iso(now) for h in health.values())
    feed = {
        "coverage": coverage_status,
        "digestGuard": guard,
        "updated": checked if not coverage_status["servedStale"] and items != old else previous.get("updated"),
        "checkedAt": checked,
        "lastSuccessfulCheck": checked if healthy else previous.get("lastSuccessfulCheck", previous.get("updated")),
        "sources": {"usable": usable, "deferred": deferred, "unchanged": unchanged, "reachable": reachable, "configured": len(FEEDS), "attempted": attempted,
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
    from news_evidence import publisher_previews
    if reviews is not None and not holds:
        feed["publisherPreviews"] = publisher_previews(items, set(reviews) | set(blocked))
    from coverage_log import coverage_log, source_scores
    feed["publisherCoverage"] = coverage_log(feed, previous)
    feed["sourceScores"] = source_scores(feed)
    try:
        from coverage_log import story_history
        archive = json.loads(Path(FEED_OUT).with_name("wire-archive.json").read_text(encoding="utf-8"))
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
        feed["googleLinks"] = resolve(rows, previous.get("googleLinks") if isinstance(previous, dict) else None)
    except Exception as error:  # A link lookup never stops the wire.
        print(f"Publisher links unavailable: {type(error).__name__}", file=sys.stderr)
    try:
        # One attributed publisher summary per story, read by the story view (data/summaries.json).
        from story_summaries import refresh as refresh_summaries
        excluded = set(reviews or ()) | set(blocked or ())   # withheld or editor-reviewed reports
        refresh_summaries(feed, Path(FEED_OUT).with_name("summaries.json"), excluded=excluded,
                          held=bool(holds) or bool(feed.get("curatedOnly")) or reviews is None)
    except Exception as error:  # A missing summary never stops the wire.
        print(f"Story summaries unavailable: {type(error).__name__}", file=sys.stderr)
    write_json(FEED_OUT, feed, separators=(",", ":"), newline=False)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headlines-only", action="store_true", help="kept for workflow compatibility; TV metadata now comes from scripts/refresh_tv.py")
    parser.parse_args()
    refresh_headlines()


if __name__ == "__main__":
    main()
