"""Read the selected monthly benchmarks from the World Bank Pink Sheet workbook."""
import io
import math
import posixpath
import re
from datetime import date, datetime
from xml.etree import ElementTree as XML
from zipfile import ZipFile

MAX_MEMBER_BYTES = 40_000_000  # a workbook part larger than this once unzipped is refused


def read_member(workbook, name):
    if workbook.getinfo(name).file_size > MAX_MEMBER_BYTES:
        raise ValueError(f"{name} is too large")
    return workbook.read(name)

PAGE = "https://www.worldbank.org/en/research/commodity-markets"
LINK = re.compile(r'https://thedocs\.worldbank\.org/en/doc/[a-zA-Z0-9-]+/related/CMO-Historical-Data-Monthly\.xlsx')
BENCHMARKS = {
    "dubai-crude": ("Dubai crude", "Crude oil, Dubai", "($/bbl)", "USD/bbl"),
    "ttf": ("Dutch TTF", "Natural gas, Europe", "($/mmbtu)", "USD/MMBtu"),
    "japan-lng": ("Japan LNG imports", "Liquefied natural gas, Japan", "($/mmbtu)", "USD/MMBtu"),
    "henry-hub": ("Henry Hub gas", "Natural gas, US", "($/mmbtu)", "USD/MMBtu"),
    "thermal-coal": ("Australian thermal coal", "Coal, Australian", "($/mt)", "USD/metric ton"),
    "wheat": ("US HRW wheat", "Wheat, US HRW", "($/mt)", "USD/metric ton"),
    "maize": ("Maize", "Maize", "($/mt)", "USD/metric ton"),
    "rice": ("Thai 5% rice", "Rice, Thai 5%", "($/mt)", "USD/metric ton"),
    "soybeans": ("Soybeans", "Soybeans", "($/mt)", "USD/metric ton"),
    "palm-oil": ("Palm oil", "Palm oil", "($/mt)", "USD/metric ton"),
    "sugar": ("World sugar", "Sugar, world", "($/kg)", "USD/kg"),
    "coffee": ("Arabica coffee", "Coffee, Arabica", "($/kg)", "USD/kg"),
    "cocoa": ("Cocoa", "Cocoa", "($/kg)", "USD/kg"),
    "gold": ("Gold", "Gold", "($/troy oz)", "USD/troy oz"),
    "silver": ("Silver", "Silver", "($/troy oz)", "USD/troy oz"),
    "copper": ("Copper", "Copper", "($/mt)", "USD/metric ton"),
    "aluminium": ("Aluminium", "Aluminum", "($/mt)", "USD/metric ton"),
    "iron-ore": ("Iron ore", "Iron ore, cfr spot", "($/dmtu)", "USD/dmtu"),
    "nickel": ("Nickel", "Nickel", "($/mt)", "USD/metric ton"),
    "urea": ("Urea", "Urea", "($/mt)", "USD/metric ton"),
    "phosphate": ("Phosphate rock", "Phosphate rock", "($/mt)", "USD/metric ton"),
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
        index = XML.fromstring(read_member(workbook, "xl/workbook.xml"))
        sheet = next((node for node in index.findall(".//{*}sheet") if node.get("name") == "Monthly Prices"), None)
        if sheet is None:
            raise ValueError("Monthly Prices worksheet missing")
        relation = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        relations = XML.fromstring(read_member(workbook, "xl/_rels/workbook.xml.rels"))
        target = next((node.get("Target") for node in relations if node.get("Id") == relation), "")
        path = posixpath.normpath(posixpath.join("xl", target)) if not target.startswith("/") else target.lstrip("/")
        if not path.startswith("xl/worksheets/"):
            raise ValueError("Unexpected worksheet path")
        strings = []
        if "xl/sharedStrings.xml" in workbook.namelist():
            shared = XML.fromstring(read_member(workbook, "xl/sharedStrings.xml"))
            strings = ["".join(node.text or "" for node in entry.findall(".//{*}t")) for entry in shared]
        prices = XML.fromstring(read_member(workbook, path))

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
