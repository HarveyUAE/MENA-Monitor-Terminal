"""Banque du Liban intermediate circulars. A title can name a rule without stating what changed."""
import html
import re
from datetime import datetime

ROOT = "https://www.bdl.gov.lb/"
LINKS = {"LB": ("Banque du Liban", ROOT + "intermediatecirculars.php")}
SOURCES = {"lb": ("LB", *LINKS["LB"], ROOT + "intermediatecirc_detail.php?id=", "release")}


def parse(key, body):
    for row in re.findall(r"<tr>(.*?)</tr>", body.decode("utf8"), re.S):
        dates = re.findall(r"<td class='circular-date'>([^<>]+)</td>", row)
        numbers = re.findall(r"<td class='circular-number'>(\d+)</td>", row)
        titles = re.findall(r"<td class='circular-title'>([^<>]+)</td>", row)
        links = re.findall(r"<a href='intermediatecirc_detail\.php\?id=(\d+)&amp;langid=EN' class='doc-link doc-link-view'", row)
        if len(numbers) != 2 or not len(dates) == len(titles) == len(links) == 1:
            continue
        try:
            date = datetime.strptime(dates[0], "%d/%m/%Y").date().isoformat()
        except ValueError:
            continue
        yield (f"Circular {numbers[1]} · {html.unescape(titles[0])}",
               SOURCES[key][3] + links[0] + "&langid=EN", date, "")


def actionable(key, row):
    return ""
