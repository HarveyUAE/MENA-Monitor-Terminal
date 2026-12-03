#!/usr/bin/env python3
"""Collect MENA headlines from public RSS feeds into data/feed.json (run every 15 minutes by GitHub Actions).
Also refreshes data/tv.json (YouTube channel ids and active live video ids for the live TV wall).
Standard library only. Usage: python scripts/fetch_feeds.py"""
import argparse, gzip, hashlib, html, json, os, re, sys, urllib.request, zlib
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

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
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/politics/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/economics/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/business/news.rss", "global", "B2"),
    ("BBC News", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", "global", "B2"),
    ("BBC News", "https://feeds.bbci.co.uk/news/business/rss.xml", "global", "B2"),
    ("Financial Times", "https://www.ft.com/middle-east-north-africa?format=rss", "global", "B2"),
    ("Financial Times", "https://www.ft.com/world/mideast?format=rss", "global", "B2"),
    ("France 24", "https://www.france24.com/en/middle-east/rss", "global", "B2"),
    ("Semafor", "https://www.semafor.com/rss.xml", "global", "B3"),
    ("Al-Monitor", "https://www.al-monitor.com/rss", "regional", "B3"),
    ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", "regional", "B3"),
    ("Amwaj.media", "https://amwaj.media/rss", "regional", "B3"),
    ("The New Arab", "https://www.newarab.com/rss", "regional", "C3"),
    ("Radio Dabanga", "https://www.dabangasudan.org/en/feed", "regional", "B3"),
    ("Sudan Tribune", "https://sudantribune.com/feed", "regional", "B3"),
    ("The Africa Report", "https://www.theafricareport.com/feed/", "regional", "B3"),
    ("MEED", "https://www.meed.com/countries/algeria/rss/feed", "business", "B3", 168),
    ("MEED", "https://www.meed.com/countries/north-africa/morocco/rss/feed", "business", "B3", 168),
    ("Gulf News", "https://gulfnews.com/feed", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/news/mena/?outputType=xml", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/business/?outputType=xml", "regional", "B3"),
    ("Daily News Egypt", "https://www.dailynewsegypt.com/feed/", "regional", "C3"),
    ("AGBI", "https://www.agbi.com/feed/", "business", "B3"),
    ("EnterpriseAM Egypt", "https://enterpriseam.com/egypt/feed/", "business", "B3"),
    ("EnterpriseAM UAE", "https://enterpriseam.com/uae/feed/", "business", "B3"),
    ("EnterpriseAM KSA", "https://enterpriseam.com/ksa/feed/", "business", "B3"),
    ("Arabian Business", "https://www.arabianbusiness.com/feed", "business", "C3"),
    ("OilPrice", "https://oilprice.com/rss/main", "business", "C3"),
    ("Splash247", "https://splash247.com/feed/", "business", "B3"),
    ("Hellenic Shipping News", "https://www.hellenicshippingnews.com/feed/", "business", "C3"),
    ("gCaptain", "https://gcaptain.com/feed/", "business", "B3"),
    ("Maritime Executive", "https://maritime-executive.com/articles.rss", "business", "B3"),
    ("Middle East Eye", "https://www.middleeasteye.net/rss", "partisan", "C3"),
    ("Iran International", "https://www.iranintl.com/en/feed", "partisan", "C3"),
    ("GN", G + "site:reuters.com+(Iran+OR+Hormuz+OR+Houthi+OR+Gulf+OR+Saudi+OR+Kuwait+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:apnews.com+(Iran+OR+Hormuz+OR+Houthi+OR+Kuwait+OR+Saudi+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:english.aawsat.com+when:1d", "aggregator", None),
    ("GN", G + "site:arabnews.com+when:1d", "aggregator", None),
    ("GN", G + "site:lloydslist.com+when:2d", "aggregator", None),
    ("GN", G + "site:spglobal.com+(oil+OR+Hormuz+OR+OPEC+OR+LNG)+when:2d", "aggregator", None),
    ("GN", G + "site:mees.com+when:7d", "aggregator", None),
    ("GN", G + "site:middleeasteye.net+when:1d", "aggregator", None),
    ("GN", G + "(Lebanon+OR+Syria+OR+Hezbollah+OR+Gaza)+when:1d", "aggregator", None),
    ("GN", G + "(Sudan+OR+Libya+OR+Iraq+oil)+when:1d", "aggregator", None),
    # --- Official and international bodies (primary sources) ---
    ("UN News", "https://news.un.org/feed/subscribe/en/news/region/middle-east/feed/rss.xml", "official", "A2"),
    ("OFSI", "https://www.gov.uk/government/organisations/office-of-financial-sanctions-implementation.atom", "official", "A1"),
    ("Arab News", "https://www.arabnews.com/rss.xml", "regional", "B3"),
    ("Gulf Times", "https://www.gulf-times.com/rssFeed/2", "regional", "C3"),
    ("Enab Baladi", "https://english.enabbaladi.net/feed/", "regional", "C3"),
    ("Atlantic Council", "https://www.atlanticcouncil.org/category/blogs/menasource/feed/", "analysis", "B3"),
    ("Crisis Group", "https://www.crisisgroup.org/rss.xml", "analysis", "B2"),
    ("CSIS", "https://www.csis.org/rss.xml", "analysis", "B3"),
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
    ("GN", G + "(%22trade+agreement%22+OR+tariffs+OR+%22foreign+direct+investment%22+OR+%22capital+controls%22+OR+%22foreign+ownership%22)+(GCC+OR+UAE+OR+Saudi+OR+Qatar+OR+Egypt+OR+Turkey+OR+Morocco+OR+Algeria+OR+Iraq+OR+Jordan)+when:2d", "aggregator", None),
    # --- Shipping, energy, Gulf money ---
    ("GN", G + "(UKMTO+OR+%22Red+Sea%22+OR+Hormuz+OR+%22Bab+el-Mandeb%22+OR+Suez)+(vessel+OR+tanker+OR+ship+OR+shipping+OR+seized+OR+attack)+when:1d", "aggregator", None),
    ("GN", G + "(OPEC%2B+OR+%22OPEC+Plus%22+OR+Aramco+OR+ADNOC+OR+QatarEnergy+OR+%22Gulf+LNG%22)+when:1d", "aggregator", None),
    ("GN", G + "site:argusmedia.com+(Middle+East+OR+Saudi+OR+Iraq+OR+Iran+OR+UAE+OR+Opec+OR+Qatar)+when:3d", "aggregator", None),
    ("GN", G + "(PIF+OR+Mubadala+OR+ADIA+OR+ADQ+OR+%22Qatar+Investment+Authority%22+OR+%22Kuwait+Investment+Authority%22+OR+%22sovereign+wealth+fund%22)+(Saudi+OR+UAE+OR+Qatar+OR+Kuwait+OR+Abu+Dhabi)+when:2d", "aggregator", None, 120),
    ("GN", G + "(Tadawul+OR+%22Dubai+Financial+Market%22+OR+%22Abu+Dhabi+Securities+Exchange%22+OR+%22Gulf+bourses%22+OR+%22Gulf+stocks%22+OR+sukuk+OR+%22Gulf+IPO%22)+when:2d", "aggregator", None),
    # --- Country depth: national outlets the direct feeds miss ---
    ("GN", G + "(site:khaleejtimes.com+OR+site:zawya.com+OR+site:english.alarabiya.net+OR+site:saudigazette.com.sa)+when:1d", "aggregator", None),
    ("GN", G + "(site:thepeninsulaqatar.com+OR+site:timesofoman.com+OR+site:gdnonline.com+OR+site:kuwaittimes.com+OR+site:dohanews.co)+when:2d", "aggregator", None),
    ("GN", G + "(site:today.lorientlejour.com+OR+site:jordantimes.com+OR+site:rudaw.net+OR+site:iranwire.com+OR+site:english.ahram.org.eg)+when:1d", "aggregator", None),
    ("GN", G + "(site:hurriyetdailynews.com+OR+site:libyaherald.com+OR+site:sudantribune.com+OR+site:english.enabbaladi.net+OR+site:moroccoworldnews.com)+when:2d", "aggregator", None),
    # --- Defence and analysis (slower, deeper) ---
    ("GN", G + "(site:breakingdefense.com+OR+site:thedefensepost.com+OR+site:defensenews.com)+(Iran+OR+Israel+OR+Gulf+OR+Saudi+OR+UAE+OR+Houthi+OR+Yemen+OR+Iraq+OR+Syria+OR+Qatar+OR+Turkey)+when:3d", "aggregator", None),
    ("GN", G + "(site:crisisgroup.org+OR+site:mei.edu+OR+site:washingtoninstitute.org+OR+site:agsi.org+OR+site:carnegieendowment.org+OR+site:ecfr.eu+OR+site:chathamhouse.org+OR+site:atlanticcouncil.org)+(Iran+OR+Gulf+OR+Saudi+OR+UAE+OR+Yemen+OR+Iraq+OR+Syria+OR+Lebanon+OR+Israel+OR+Sudan+OR+Libya+OR+Egypt)+when:7d", "analysis", None),
]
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
    "U.S. Department of State", "U.S. Central Command",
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
}
OFFICIAL = {"U.S. Department of the Treasury", "Treasury", "IMF", "UN News", "OFAC", "OFSI",
            "U.S. Department of State", "U.S. Central Command"}
# Headline-only Google News index links to Tier-1 outlets inherit B reliability but are credibility-capped at 3 (B3).
RELIABLE = {
    "Reuters": "B3", "AP News": "B3", "Associated Press": "B3",
    "Lloyd's List": "B3", "S&P Global": "B3", "Bloomberg": "B3", "Bloomberg.com": "B3",
    "Asharq Al-Awsat": "B3", "ASHARQ AL-AWSAT English": "B3", "Arab News": "B3",
    "The National": "B3", "Al-Monitor": "B3", "MEES": "B3",
    "The Times of Israel": "B3", "Times of Israel": "B3",
    "Financial Times": "B3", "The Wall Street Journal": "B3", "The New York Times": "B3", "The Guardian": "B3",
    "The Washington Post": "B3", "AFP": "B3", "Khaleej Times": "B3", "Zawya": "B3", "L'Orient Today": "B3",
    "Argus Media": "B3", "Lloyd's List": "B3", "Crisis Group": "B3", "Middle East Institute": "B3",
    "The Washington Institute": "B3", "Carnegie Endowment": "B3", "Chatham House": "B3", "ECFR": "B3",
    "Atlantic Council": "B3", "AGSIW": "B3", "Breaking Defense": "B3", "Defense News": "B3",
    "Stimson Center": "B3", "World Politics Review": "B3", "Geopolitical Monitor": "C3",
    "Responsible Statecraft": "C3", "War on the Rocks": "C3", "The Diplomat": "C3",
    "U.S. Department of the Treasury": "A1", "Treasury": "A1", "OFAC": "A1", "OFSI": "A1", "IMF": "A2", "UN News": "A2",
    "U.S. Department of State": "A2", "U.S. Central Command": "A2",
}
SRC_ALIAS = {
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
    "International Crisis Group": "Crisis Group", "Crisis Group | International Crisis Group": "Crisis Group",
    "The Washington Institute for Near East Policy": "The Washington Institute", "Middle East Institute (MEI)": "Middle East Institute",
    "Carnegie Endowment for International Peace": "Carnegie Endowment", "European Council on Foreign Relations": "ECFR",
    "Arab Gulf States Institute in Washington": "AGSIW", "Arab Gulf States Institute - AGSI": "AGSIW", "Argus": "Argus Media", "Lloyd's List Intelligence": "Lloyd's List",
    "Treasury (.gov)": "U.S. Department of the Treasury", "Home (.gov)": "U.S. Department of the Treasury",
    "fatf-gafi.org": "FATF", "IMF eLibrary": "IMF", "International Monetary Fund": "IMF", "UN News": "UN News",
    "Reuters.com": "Reuters", "The Guardian US": "The Guardian", "WSJ": "The Wall Street Journal",
    "Anadolu Ajansı": "Anadolu Agency", "Asharq Al-Awsat - English": "Asharq Al-Awsat",
    "Office of Foreign Assets Control": "OFAC", "Office of Financial Sanctions Implementation": "OFSI",
    "International Monetary Fund": "IMF", "Welcome to the United Nations": "UN News",
    "Qatar news agency": "QNA", "Qatar News Agency": "QNA", "Global Trade Review (GTR)": "Global Trade Review",
    "The Legal 500": "Legal 500", "www.wam.ae": "WAM", "Emirates News Agency - WAM": "WAM", "AFP.com": "AFP", "DW.com": "DW", "MEED": "Middle East Economic Digest",
    "The Banker": "TheBanker.com", "Gulf Business Magazine": "Gulf Business", "Forbes Middle East English": "Forbes Middle East",
}
STATE = {
    "WAM", "Emirates News Agency", "QNA", "Sharjah24", "Tehran Times", "Press TV", "PressTV", "IRNA", "Tasnim News Agency",
    "Fars News Agency", "وكالة الأنباء السعودية", "Saudi Press Agency",
}
PARTISAN = {"Middle East Eye", "Iran International", "thecradle.co"}
LOCAL_GENERAL = {"Gulf News", "The National", "Daily News Egypt", "Arabian Business", "Gulf Times"}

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
    """Whether a headline is safe to present verbatim to an English reader."""
    return bool(title and not NON_ENGLISH_SCRIPT.search(title))


KW = re.compile(
    r"\b(Iran|Iranian|Tehran|Hormuz|Houthi|Yemen|Red Sea|Saudi|Riyadh|Aramco|UAE|Emirat\w*|Dubai|Abu Dhabi|ADNOC|Qatar|QatarEnergy|Doha|Kuwait|Oman|Bahrain|Gulf|GCC|Egypt|Cairo|Suez|Misr|EGX|EGP|CBE|TASI|ADX|DFM|SAMA|QCB|CBUAE|SABIC|Israel\w*|Gaza|Palestin\w*|Lebanon|Hezbollah|Syria|Iraq|Baghdad|Kurd\w*|Turkey|Turkish|Erdogan|Libya|Sudan|Jordan|OPEC|Brent|LNG|tanker|PIF|Tadawul|sukuk|Morocco|Algeria|Tunisia|Somalia|Somaliland|Ethiopia|Eritrea|Djibouti|Mideast|Middle East|CENTCOM|UKMTO|blockade|DFSA|FSRA|ADGM|DIFC|QFCRA|MENAFATF|Capital Market Authority|Mubadala|ADIA|ADQ|QIA)\b",
    re.I,
)
RISK_KW = re.compile(
    r"\b(strike\w*|attack\w*|missile\w*|drone\w*|killed|killing|war\b|military|clash\w*|troops|bomb\w*|raid\w*|nuclear|IRGC|Houthi\w*|Hezbollah|Hamas|RSF|IDF|CENTCOM|UKMTO|UNIFIL|ceasefire|truce|talks|summit|negotiat\w*|envoy|mediat\w*|diplomat\w*|minister\w*|president|king|crown prince|parliament|cabinet|election\w*|sanction\w*|OFAC|blockade|tariff\w*|embargo|Treasury|designat\w*|tanker\w*|shipping|vessel\w*|freight|port\b|ports\b|maritime|container\w*|Hormuz|Bab el-Mandeb|Red Sea|Suez|\boil\b|gas\b|LNG|refiner\w*|OPEC\+?|crude|Brent|Aramco|ADNOC|Sonatrach|pipeline\w*|stock\w*|bond\w*|sukuk|IPO\w*|bank\w*|central bank|econom\w*|GDP|inflation|currency|devaluat\w*|peg|reserves|deficit|debt|CDS|rating\w*|Moody|Fitch|S&P|IMF|World Bank|invest\w*|fund\w*|SWF|PIF|Mubadala|ADIA|ADQ|QIA|KIA|market\w*|budget|fiscal|deal\w*|billion|million|export\w*|import\w*|trade|security|intelligence|espionage|spy|cyber|arrest\w*|court|crackdown|smuggl\w*|protest\w*|unrest|refugee\w*|aid|famine|hunger|water|dam|GERD|regulat\w*|AML|money laundering|laundering|terrorist financing|FATF|grey list|gray list|compliance|enforcement|penalt\w*|fined|fines|licen[cs]\w*|fraud|bribery|corruption|asset freeze)\b",
    re.I,
)
INFRASTRUCTURE_ASSET = re.compile(r"\b(?:airport|railway|rail link|desalination|wastewater|power grid|solar plant)\b", re.I)
INFRASTRUCTURE_DECISION = re.compile(r"\b(?:tender\w*|bids?|contracts?|project financ\w*|prequalif\w*|awards?)\b", re.I)


def infrastructure_decision(title):
    return bool(INFRASTRUCTURE_ASSET.search(title) and INFRASTRUCTURE_DECISION.search(title))


def report_tag(title, desc):
    return "Markets" if infrastructure_decision(title) else classify_scored(title, desc, TAGS, "Diplomacy")


# The terminal is English reader-facing. We do not machine-translate a headline:
# a translation can introduce an untraceable claim. Direct feeds are selected from
# English publishers; this guard rejects non-Latin-script titles that leak through
# an aggregator or a changed publisher feed.
NON_ENGLISH_SCRIPT = re.compile(r"[\u0400-\u052f\u0590-\u05ff\u0600-\u06ff\u0700-\u074f\u0780-\u07bf\u3040-\u30ff\u3400-\u9fff\ua000-\ua4cf\uac00-\ud7af]")
GENERIC_HEADLINE = re.compile(
    r"(?:(?:morning|evening|daily|midday|news) (?:briefing|recap|roundup)|welcome|good morning|good evening|closing summary|latest updates)[.!]?",
    re.I,
)
NOISE = re.compile(
    r"boat show|air ?show|award|festival|celebrat|fashion|recipe|football|soccer|cricket|tennis|golf|basketball|\bFIBA\b|\bNBA\b|Gilas|halftime|playoffs|tournament|championship|World Cup qualifier|Formula 1|\bF1\b|Grand Prix|concert|film|movie|cinema|theatre review|movie review|film review|^Review:|Sherlock Holmes|mahjong|luxury|villa|penthouse|restaurant|Black Friday|White Friday|\bsale\b|discount|wedding|horoscope|weather|lifestyle|celebrity|influencer|tourism campaign|perfume|real estate launch|property launch|lottery|raffle|black-point|safe driving|smoke-free|yacht|SailGP|sailing|regatta|Pro League|Premier League|Champions League|\bstriker\b|goalkeeper|f-bomb|entertainer|visits .{0,40}(show|exhibition|stand|pavilion)",
    re.I,
)

THEATRES = [
    ("hormuz", r"\b(Hormuz|UKMTO|JMIC|Khasab|Fujairah|Ras Laffan|Strait of Hormuz)\b"),
    ("redsea", r"\b(Houthi\w*|Ansar Allah|Red Sea|Bab el-Mandeb|Bab al-Mandab|Yemen\w*|Sanaa|Jazan|Yanbu|Aden|Suez)\b"),
    ("opec", r"\b(OPEC\+?|Brent|oil quota|production ceiling|output cut|crude price|oil price|Aramco OSP)\b"),
    ("iran", r"\b(Iran\w*|Tehran|IRGC|Khamenei|Araghchi|Pezeshkian|Isfahan|Natanz|Fordow|nuclear)\b"),
    ("levant", r"\b(Israel\w*|Gaza|West Bank|Netanyahu|Jerusalem|IDF|Knesset|Jordan\w*|Amman|Hamas|Palestin\w*)\b"),
    ("lebanon", r"\b(Lebanon|Lebanese|Hezbollah|Beirut|UNIFIL|Litani)\b"),
    ("syria", r"\b(Syria\w*|Damascus|Aleppo|Idlib|Latakia|Golan)\b"),
    ("iraq", r"\b(Iraq\w*|Baghdad|Kurd\w*|Erbil|Basra|Kirkuk)\b"),
    ("sudan", r"\b(Sudan\w*|Khartoum|RSF|SAF|Darfur|El Fasher|Port Sudan)\b"),
    ("turkey", r"\b(Turkey|Turkish|T[uü]rkiye|Erdogan|Ankara|PKK|lira)\b"),
    ("horn", r"\b(Somalia|Somaliland|Ethiopia\w*|Eritrea\w*|Djibouti|Addis Ababa|Mogadishu)\b"),
    ("libya", r"\b(Libya\w*|Tripoli|Benghazi|Haftar|NOC)\b"),
    ("nile", r"\b(Egypt\w*|Cairo|Nile|GERD|Aswan|Egyptian pound)\b"),
    ("maghreb", r"\b(Morocco|Moroccan|Algeria\w*|Tunisia\w*|Western Sahara|Rabat|Algiers|Tunis|Sonatrach|Polisario)\b"),
    ("eastmed", r"\b(Cyprus|Eastern Mediterranean|Leviathan|Tamar|Karish|EastMed)\b"),
    ("gulf", r"\b(Saudi|Riyadh|Aramco|PIF|Tadawul|UAE|Emirat\w*|Dubai|Abu Dhabi|ADNOC|ADX|DFM|Mubadala|ADIA|ADQ|Qatar\w*|Doha|QIA|Kuwait\w*|Oman\w*|Muscat|Duqm|Bahrain\w*|Manama|GCC|sukuk|Gulf)\b"),
]
TAGS = [
    ("Conflict", r"\b(strike\w*|attack\w*|missile\w*|drone\w*|kill\w*|war\b|military|clash\w*|troops|bomb\w*|raid\w*|IDF|IRGC|UNIFIL|peacekeeper\w*|disarm\w*|casualt\w*|hostage\w*|intercept\w*|shelling|airspace|spy|espionage|navy|armed|fighter\w*|insurgent\w*|smuggl\w*|famine|hunger)\b"),
    ("Shipping", r"\b(tanker\w*|shipping|vessel\w*|freight|port\b|ports\b|ships?\b|maritime|container\w*|transit\w*|rerout\w*|war-risk|convoy|escort)\b"),
    ("Sanctions", r"\b(sanction\w*|OFAC|OFSI|blockade|Treasury|designat\w*|embargo|export control\w*|blacklist\w*|asset freeze|shadow bank\w*|illicit financ\w*|general licen[cs]e|sanctions evasion)\b"),
    ("Energy", r"\b(oil\b|gas\b|LNG|refiner\w*|OPEC\+?|crude|Brent|Aramco|ADNOC|Sonatrach|pipeline\w*|energy|petrochemical\w*|barrels|mb/d|quota)\b"),
    ("Markets", r"\b(stock\w*|bond\w*|sukuk|IPO\w*|bank\w*|econom\w*|GDP|inflation|currency|devaluat\w*|reserves|deficit|debt|CDS|rating\w*|IMF|invest\w*|fund\w*|SWF|PIF|Mubadala|ADIA|QIA|Tadawul|ADX|DFM|market\w*|budget|fiscal|deal\w*|billion|million|capital controls?|trade agreement|tariffs?|foreign ownership|financial free zones?|interest rates?|rate (?:hikes?|cuts?)|borrowing costs)\b"),
    ("Diplomacy", r"\b(talks|ceasefire|minister\w*|summit|negotiat\w*|envoy|mediat\w*|truce|diplomat\w*|embassy|ambassador|treaty|accord|UN\b|United Nations|coalition|election\w*|parliament|court|ruling)\b"),
]


def fetch(url, timeout=25):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept-Encoding": "gzip, deflate",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(8_000_000)
        enc = r.headers.get("Content-Encoding", "")
    if enc == "gzip":
        data = gzip.decompress(data)
    elif enc == "deflate":
        data = zlib.decompress(data)
    return data


def tag(e):
    return e.split("}", 1)[-1]


def parse(data):
    root = ET.fromstring(data)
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
            elif ct in ("pubDate", "published", "date", "updated"):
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
        if not d.get("desc") and d.get("content"):
            d["desc"] = d["content"]
        # In Atom feeds a revision is often listed first. Keep the publisher's
        # original time whenever it exists so editing does not make an old story new.
        d["date"] = next((d[key] for key in ("published", "pubDate", "date", "updated") if d.get(key)), "")
        out.append(d)
    return out


def to_utc(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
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
    return clean(s, n, ellipsis=True)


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
        h.update({"fails": 0, "lastOk": iso(now), "next": None, "error": ""})
    else:
        fails = int(h.get("fails") or 0) + 1
        rest = 0 if fails < 2 else min(15 * 2 ** (fails - 2), 360)
        h.update({"fails": fails, "error": error[:120], "next": iso(now + timedelta(minutes=rest)) if rest else None})
    health[k] = h


def get(f):
    try:
        return f, parse(fetch(f[1])), ""
    except Exception as e:
        print("feed failed:", f[0], f[1][:60], repr(e)[:80], file=sys.stderr)
        return f, None, repr(e)


def gn_label(src_base):
    return ("official" if src_base in OFFICIAL else "state" if src_base in STATE
            else "partisan" if src_base in PARTISAN else "aggregator")


def collect(now, health):
    items, reachable = [], 0
    active = [f for f in FEEDS if due(f, health, now)]
    with ThreadPoolExecutor(16) as ex:
        for f, entries, error in ex.map(get, active):
            name, url, label, grade = f[:4]
            keep = f[4] if len(f) > 4 else None
            note_health(f, health, now, entries is not None, error)
            if entries is None:
                continue
            reachable += 1
            open_query = name == "GN" and "site:" not in url
            keep = keep or (ANALYSIS_HOURS if label in ("analysis", "official") else KEEP_HOURS)
            cut = now - timedelta(hours=keep)
            for it in entries:
                d = to_utc(it.get("date"))
                if not d or d < cut or d > now + PUBLICATION_SKEW:
                    continue
                title = clean(it.get("title"), 300)
                desc = clean_summary(it.get("desc"), title, 300)
                src, lab, gr = name, label, grade
                if name == "GN":
                    raw_src = it.get("src") or (title.rsplit(" - ", 1)[-1] if " - " in title else "Google News")
                    if title.endswith(" - " + raw_src):
                        title = title[: -len(raw_src) - 3]
                    src_base = norm_src(raw_src)
                    if BLOCKED_SRC.search(src_base) or (open_query and src_base not in TRUSTED_OUTLETS):
                        continue
                    desc = ""
                    gr = RELIABLE.get(src_base, "C3")
                    lab = "analysis" if label == "analysis" else gn_label(src_base)
                    src = src_base + " (via Google News)"
                text = title + " " + desc
                if not reader_safe_title(title) or not editorial_keep(title, src):
                    continue
                # Think-tank coverage must name the region in its headline.
                if off_topic(it.get("link", ""), title) or not KW.search(title if lab == "analysis" else text):
                    continue
                if lab != "analysis" and not (RISK_KW.search(text) or STRATEGIC_ECONOMICS.search(title) or infrastructure_decision(title)):
                    continue
                tg = report_tag(title, desc)
                th = classify_scored(title, desc, THEATRES, "gulf")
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
                    "grade": gr or "C3",
                    "alsoReportedBy": [],
                    "reportingOrigin": reporting_origin(src, it.get("desc") or ""),
                    "auto": True,
                    **({"gnSite": True} if name == "GN" and not open_query else {}),
                    **({"keepHours": keep} if keep != KEEP_HOURS else {}),
                })
    return items, reachable, len(active)


STOP = set("""a an the and or of to in on for with by at from as is are was were be been has have had will would
could should may might after before over under into about amid says said say new its it this that than more
than also not no up out off how why what who when where which while report reports reported""".split())


def title_tokens(title):
    words = re.findall(r"[a-z0-9]+", title.lower().replace("'s ", " "))
    return frozenset(w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if len(w) > 2 and w not in STOP)


SPORT_CULTURE_PATH = re.compile(r"/(?:sport|sports|entertainment|celebrity|lifestyle)(?:/|$)", re.I)
SPORT_CULTURE_RELEVANCE = re.compile(r"\b(?:sovereign|sanction\w*|boycott\w*|invest\w*|ownership|war|geopolit\w*|diplomat\w*)\b", re.I)


def off_topic(url, title):
    try:
        path = urlsplit(url).path
    except (TypeError, ValueError):
        path = ""
    if SPORT_CULTURE_PATH.search(path):
        return not (KW.search(title) and SPORT_CULTURE_RELEVANCE.search(title))
    return bool(GENERIC_HEADLINE.fullmatch(title.strip()) or NOISE.search(title))


def grade_rank(x):
    g = x.get("grade") or "C3"
    return ("ABCDEF".find(g[0]) if g[0] in "ABCDEF" else 9, g[1:] or "9",
            1 if x.get("source", "").endswith(" (via Google News)") else 0)


def group_stories(items, window_hours=36):
    """Group reports of the same event under one story id. The strongest report lists the other outlets
    under alsoReportedBy. Copies from the same outlet (repeats, or a Google News mirror of an article we
    already have directly) are dropped; every other outlet's report is kept intact."""
    gn = " (via Google News)"
    stories, out = [], []
    newest_first = sorted(items, key=lambda item: item["t"], reverse=True)
    for x in sorted(newest_first, key=grade_rank):
        toks, t = title_tokens(x["title"]), to_utc(x["t"])
        base = x["source"].replace(gn, "")
        story, best = None, 0.0
        if len(toks) >= 3:
            for st in stories:
                if abs((st["t"] - t).total_seconds()) > window_hours * 3600:
                    continue
                sim = max((len(toks & m) / len(toks | m) for m in st["toks"] if toks & m), default=0.0)
                if sim > best:
                    story, best = st, sim
        if story and best >= 0.45:
            lead = story["lead"]
            lead_base = lead["source"].replace(gn, "")
            # Only true copies are folded: the same outlet twice, or its Google News mirror. Other outlets'
            # reports stay as separate articles so the event view can count them as evidence.
            dup = any(b == base and (len(toks & m) / len(toks | m) >= 0.75 or
                                     (src.endswith(gn) != x["source"].endswith(gn) and len(toks & m) / len(toks | m) >= 0.5))
                      for m, b, src in zip(story["toks"], story["bases"], story["sources"]))
            also = lead.setdefault("alsoReportedBy", [])
            if base != lead_base and base not in also:
                also.append(base)
            if dup:
                continue
            x["story"] = lead["story"]
            x["alsoReportedBy"] = [s for s in x.get("alsoReportedBy", []) if s != base]
            story["toks"].append(toks); story["bases"].append(base); story["sources"].append(x["source"])
            out.append(x)
            continue
        x["story"] = hashlib.sha1(canonical_url(x.get("url", "")).encode()).hexdigest()[:10]
        stories.append({"lead": x, "t": t, "toks": [toks], "bases": [base], "sources": [x["source"]]})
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
    try:
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            return ""
        query = urlencode([(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
                           if not k.lower().startswith(("utm_", "at_"))])
        return urlunsplit((url.scheme, url.netloc.lower(), url.path, query, ""))
    except (TypeError, ValueError):
        return ""


def held_news_urls():
    """Read operator-only holds injected by the scheduled workflows."""
    values = json.loads(os.environ.get("MENA_HELD_NEWS_URLS") or "[]")
    if not isinstance(values, list) or not all(isinstance(url, str) and moderation_url(url) for url in values):
        raise ValueError("Invalid MENA_HELD_NEWS_URLS")
    return {moderation_url(url) for url in values}


def moderation_url(url):
    key = canonical_url(url)
    fragment = urlsplit(url).fragment if key else ""
    return key + "#" + fragment if fragment else key


def news_url_allowed(item, holds):
    key = moderation_url(item.get("url"))
    return key not in holds and key.split("#", 1)[0] not in holds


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


def merge(new, old, now):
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
        if not reader_safe_title(title) or BLOCKED_SRC.search(src_base) or off_topic(url, title):
            continue
        if not editorial_keep(title, src_base):
            continue
        if is_gn and not raw.get("gnSite") and src_base not in TRUSTED_OUTLETS:
            continue
        desc = "" if is_gn else clean_summary(raw.get("summary"), title, 300)
        text = title + " " + desc
        analysis = raw.get("label") == "analysis"
        if not KW.search(title if analysis else text) or (
            not analysis and not (RISK_KW.search(text) or STRATEGIC_ECONOMICS.search(title) or infrastructure_decision(title))
        ):
            continue
        tg = report_tag(title, desc)
        th = classify_scored(title, desc, THEATRES, "gulf")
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
    out = group_stories(list(byurl.values()))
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
        k = x["source"]
        per[k] = per.get(k, 0) + 1
        if per[k] <= PER_SOURCE:
            capped.append(x)
    return sorted(capped[:MAX_ITEMS] + slow, key=lambda x: x["t"], reverse=True)


DIRECT_HLS = {
    "Al Jazeera English": "https://live-hls-apps-aje-fa.getaj.net/AJE/index.m3u8",
    "Al Jazeera Arabic": "https://live-hls-web-aja.getaj.net/AJA/index.m3u8",
    "Al Arabiya": "https://shls-live-enc.edgenextcdn.net/out/v1/f5f319206ed740f9a831f2097c2ead23/index.m3u8",
    "Sky News Arabia": "https://live-stream.skynewsarabia.com/c-horizontal-channel/horizontal-stream/index.m3u8",
    "Asharq News": "https://shd-gcp-live.edgenextcdn.net/live/bitmovin-asharq/10ae30c64e21402c8116a7fb1e5aa789/index.m3u8",
    "i24NEWS English": "https://i24newsenglish-cdn.encoders.immergo.tv/master.m3u8",
    "BBC News Arabic": "https://vs-hls-pushb-ww-live.akamaized.net/x=4/i=urn:bbc:pips:service:bbc_arabic_tv/pc_hd_abr_v2.m3u8",
    "France 24 English": "https://live.france24.com/hls/live/2037218-b/F24_EN_HI_HLS/master_5000.m3u8",
    "DW News": "https://dwamdstream102.akamaized.net/hls/live/2015525/dwstream102/index.m3u8",
    "TRT World": "https://tv-trtworld.medya.trt.com.tr/master.m3u8",
    "Bloomberg TV": "https://www.bloomberg.com/media-manifest/streams/eu.m3u8",
    "Sky News": "https://linear901-oo-hls0-prd-gtm.delivery.skycdp.com/17501/sde-fast-skynews/master.m3u8",
    "CNBC Arabia": "https://cnbc-live.akamaized.net/cnbc/master.m3u8",
}


def refresh_tv(now):
    try:
        tv = json.load(open(TV_OUT))
    except Exception:
        tv = {"channels": {}}
    handles = {
        "Al Jazeera English": "aljazeeraenglish",
        "Al Jazeera Arabic": "aljazeera",
        "Al Arabiya": "AlArabiya",
        "Sky News Arabia": "skynewsarabia",
        "Asharq News": "asharqnews",
        "i24NEWS English": "i24NEWS_EN",
        "BBC News Arabic": "BBCNewsArabic",
        "France 24 English": "France24_en",
        "DW News": "dwnews",
        "TRT World": "trtworld",
        "Bloomberg TV": "markets",
        "Sky News": "SkyNews",
        "CNBC Arabia": "CNBCArabia",
    }
    prev_ch = tv.get("channels", {})
    last = tv.get("updated")
    all_present = all(name in prev_ch for name in handles)
    all_hls = all(prev_ch.get(name, {}).get("hls") == DIRECT_HLS.get(name) for name in handles)
    if last and to_utc(last) and (now - to_utc(last)) < timedelta(hours=2) and all_present and all_hls:
        return False
    ch = dict(prev_ch)
    for name, h in handles.items():
        hls_url = DIRECT_HLS.get(name)
        existing = ch.get(name, {})
        try:
            try:
                s = fetch(f"https://www.youtube.com/@{h}/live", 20).decode("utf8", "replace")
            except Exception:
                s = fetch(f"https://www.youtube.com/@{h}", 20).decode("utf8", "replace")
            m = (
                re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', s)
                or re.search(r'"channelId":"(UC[\w-]{22})"', s)
                or re.search(r'"externalId":"(UC[\w-]{22})"', s)
                or re.search(r'<meta itemprop="identifier" content="(UC[\w-]{22})"', s)
            )
            vid = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', s)
            is_live = bool(re.search(r'"isLive":true', s))
            if m:
                entry = {"channel": m.group(1), "handle": h}
                if vid and is_live:
                    entry["video"] = vid.group(1)
                if hls_url:
                    entry["hls"] = hls_url
                ch[name] = entry
            elif hls_url and existing:
                entry = dict(existing)
                entry["hls"] = hls_url
                ch[name] = entry
        except Exception as e:
            print("tv lookup failed:", name, repr(e)[:80], file=sys.stderr)
            if hls_url and existing:
                entry = dict(existing)
                entry["hls"] = hls_url
                ch[name] = entry
    if ch == prev_ch and os.path.exists(TV_OUT):
        return False
    json.dump({"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "channels": ch}, open(TV_OUT, "w"), indent=1)
    return True


def iso(now):
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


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
    new, reachable, attempted = collect(now, health)
    allowed_old = [item for item in old if news_url_allowed(item, holds)]
    allowed_new = [item for item in new if news_url_allowed(item, holds)]
    items = merge(allowed_new, allowed_old, now) if reachable else [
        item for item in allowed_old if editorial_keep(item.get("title", ""), item.get("source", ""))
        and not off_topic(item.get("url", ""), item.get("title", ""))
    ]
    checked = iso(datetime.now(timezone.utc))
    resting = sorted((h.get("name", k), h.get("next")) for k, h in health.items() if h.get("next"))
    # A failed or heavily degraded pass should not reset the wire's freshness clock.
    healthy = attempted and reachable * 2 >= attempted
    feed = {
        "updated": checked if items != old else previous.get("updated"),
        "checkedAt": checked,
        "lastSuccessfulCheck": checked if healthy else previous.get("lastSuccessfulCheck", previous.get("updated")),
        "sources": {"reachable": reachable, "configured": len(FEEDS), "attempted": attempted,
                    "resting": [{"name": n, "until": u} for n, u in resting]},
        "curatedOnly": bool(holds),
        "latestPublishedAt": max((x["t"] for x in items if (published := to_utc(x.get("t"))) and published <= now), default=None),
        "latestFirstSeenAt": max((x["firstSeenAt"] for x in items if x.get("firstSeenAt")), default=None),
        "stories": len({x.get("story") for x in items}),
        "count": len(items),
        "health": health,
        "items": items,
    }
    with open(FEED_OUT, "w", encoding="utf8") as f:
        json.dump(feed, f, ensure_ascii=False, separators=(",", ":"))
    print(f"feed: {reachable}/{attempted} attempted sources reachable ({len(FEEDS)} configured, {len(resting)} resting), "
          f"{len(new)} candidates, {len(items)} kept in {feed['stories']} stories")
    for n, u in resting:
        print("  resting:", n, "until", u)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headlines-only", action="store_true")
    mode.add_argument("--tv-only", action="store_true")
    args = parser.parse_args()
    if not args.tv_only:
        refresh_headlines()
    if not args.headlines_only:
        print("tv refreshed" if refresh_tv(datetime.now(timezone.utc)) else "tv unchanged")


if __name__ == "__main__":
    main()
