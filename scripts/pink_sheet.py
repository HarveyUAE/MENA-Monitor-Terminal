"""Read the selected monthly benchmarks from the World Bank Pink Sheet workbook."""
import io
import math
import posixpath
import re
from datetime import date, datetime
from xml.etree import ElementTree as XML
from zipfile import ZipFile

PAGE = "https://www.worldbank.org/en/research/commodity-markets"
LINK = re.compile(r'https://thedocs\.worldbank\.org/en/doc/[a-zA-Z0-9-]+/related/CMO-Historical-Data-Monthly\.xlsx')
BENCHMARKS = {
    "ttf": ("Dutch TTF gas", "Natural gas, Europe", "($/mmbtu)", "USD/MMBtu"),
    "japan-lng": ("Japan LNG imports", "Liquefied natural gas, Japan", "($/mmbtu)", "USD/MMBtu"),
    "wheat": ("US hard red winter wheat", "Wheat, US HRW", "($/mt)", "USD/metric ton"),
}


def cell_value(cell, strings):
    value = cell.findtext("{*}v")
    if cell.get("t") == "s":
        return strings[int(value)]
    if cell.get("t") == "inlineStr":
        return "".join(node.text or "" for node in cell.findall(".//{*}t"))
    return value


def monthly_prices(body, start, today):
    with ZipFile(io.BytesIO(body)) as workbook:
        index = XML.fromstring(workbook.read("xl/workbook.xml"))
        sheet = next((node for node in index.findall(".//{*}sheet") if node.get("name") == "Monthly Prices"), None)
        if sheet is None:
            raise ValueError("Monthly Prices worksheet missing")
        relation = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        relations = XML.fromstring(workbook.read("xl/_rels/workbook.xml.rels"))
        target = next((node.get("Target") for node in relations if node.get("Id") == relation), "")
        path = posixpath.normpath(posixpath.join("xl", target)) if not target.startswith("/") else target.lstrip("/")
        if not path.startswith("xl/worksheets/"):
            raise ValueError("Unexpected worksheet path")
        strings = []
        if "xl/sharedStrings.xml" in workbook.namelist():
            shared = XML.fromstring(workbook.read("xl/sharedStrings.xml"))
            strings = ["".join(node.text or "" for node in entry.findall(".//{*}t")) for entry in shared]
        prices = XML.fromstring(workbook.read(path))

    def columns(row):
        return {cell.get("r").rstrip("0123456789"): cell_value(cell, strings)
                for cell in row.findall("{*}c") if cell.get("r")}

    rows = {row.get("r"): columns(row) for row in prices.findall(".//{*}row")}
    release = next((row["A"].removeprefix("Updated on ") for row in rows.values()
                    if (row.get("A") or "").startswith("Updated on ")), "")
    released = datetime.strptime(release, "%B %d, %Y").date()
    if released > today:
        raise ValueError("Pink Sheet release is dated in the future")
    headers = {value.strip(): col for col, value in rows["5"].items() if value}
    results = {}
    for key, (_, heading, workbook_unit, _) in BENCHMARKS.items():
        col = headers.get(heading)
        if col is None or rows["6"].get(col) != workbook_unit:
            raise ValueError(f"Missing or changed source column: {heading}")
        observations = {}
        for row in rows.values():
            period, raw = row.get("A") or "", row.get(col)
            if not re.fullmatch(r"\d{4}M\d{2}", period) or raw in (None, "", "…", "...", "—"):
                continue
            day = date.fromisoformat(period.replace("M", "-") + "-01")
            if not start <= day < today.replace(day=1):
                continue
            value = float(raw)
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"Invalid observation: {heading}")
            observations[day.isoformat()] = value
        results[key] = sorted(observations.items())
    return released.isoformat(), results
