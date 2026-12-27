"""Read two narrowly specified CBRT monthly observations, never infer missing values."""
import html
import re
import subprocess
from datetime import datetime, timedelta

FX = "Foreign Exchange Assets and Liabilities of Non-Financial Companies"
CPI = "Sectoral Inflation Expectations"
FILES = {FX: "monthlydevelopments.pdf", CPI: "SIE-Report.pdf"}


def series(title, date):
    name, _, period = title.partition(" (")
    if name in FILES:
        day = datetime.fromisoformat(date[:10])
        if name == FX:
            day = (day.replace(day=1) - timedelta(days=1)).replace(day=1) - timedelta(days=1)
        if period == day.strftime("%B %Y)"):
            return name, period[:-1]
    return "", ""


def observation(title, date, text):
    name, period = series(title, date)
    text = " ".join(text.split())
    if not name or f"{name} | {period}" not in text.replace("|" + period, "| " + period):
        return ""
    if name == FX:
        previous = (datetime.strptime(period, "%B %Y") - timedelta(days=1)).strftime("%B %Y")
        delta = r"(?:increased|decreased) by USD [0-9]{1,3}(?:,[0-9]{3}){0,2} million"
        pattern = (rf"According to the table of {FX} as of {period}, assets {delta} "
                   rf"while liabilities {delta}, compared to {previous}\.")
    else:
        pattern = (rf"In {period}, 12-month-ahead annual inflation expectations, compared to the previous month, "
                   r"(?:increased|decreased) by [0-9]{1,2}\.[0-9]{2} points to [0-9]{1,3}\.[0-9]{2} percent "
                   r"for market participants(?=[,. ])")
    matches = re.findall(pattern, text)
    return matches[0] if len(matches) == 1 else ""


def valid_observation(title, date, summary):
    name, period = series(title, date)
    return bool(name and summary and observation(title, date, f"{name} | {period} {summary}.") == summary)


def extract(title, date, landing, fetch):
    name, period = series(title, date)
    if not name:
        return ""
    page = landing.decode("utf8")
    hrefs = re.findall(rf'<h2 class="type-h2">Monthly Developments - {period}</h2>\s*'
                       r'<div class="block-rules">\s*<a [^>]*?href="([^"]+)"', page)
    if len(hrefs) != 1:
        return ""
    path = html.unescape(hrefs[0])
    if not re.fullmatch(r"/wps/wcm/connect/([0-9a-f-]{36})/" + re.escape(FILES[name])
                        + r"\?MOD=AJPERES&CACHEID=ROOTWORKSPACE-\1-[a-zA-Z0-9._-]+", path):
        return ""
    pdf = fetch("https://www.tcmb.gov.tr" + path)
    if not pdf.startswith(b"%PDF-"):
        return ""
    result = subprocess.run(["pdftotext", "-layout", "-f", "2", "-l", "2", "-", "-"],
                            input=pdf, capture_output=True, timeout=6, check=True, env={"PATH": "/usr/bin:/bin"})
    return observation(title, date, result.stdout.decode("utf8"))
