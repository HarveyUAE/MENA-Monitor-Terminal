import io
import unittest
from datetime import date
from zipfile import ZipFile

from pink_sheet import BENCHMARKS, monthly_prices


def workbook(unit="($/mmbtu)"):
    def cell(ref, value):
        return f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'
    def row(number, values):
        return f'<row r="{number}">' + "".join(cell(f"{column}{number}", value)
                                               for column, value in values.items()) + "</row>"
    body = io.BytesIO()
    with ZipFile(body, "w") as book:
        book.writestr("xl/workbook.xml", '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Monthly Prices" r:id="rId2"/></sheets></workbook>')
        book.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        extras={key: f"Z{chr(65+i)}" for i,key in enumerate(BENCHMARKS)
                if key not in {"wheat","ttf","japan-lng","coffee","cocoa","sugar"}}
        headings={col:BENCHMARKS[key][1] for key,col in extras.items()}
        units={col:BENCHMARKS[key][2] for key,col in extras.items()}
        # Include nearby alternatives to catch accidental benchmark substitutions.
        softs = {"I": "Cocoa", "J": "Coffee, Arabica", "K": "Coffee, Robusta",
                 "L": "Sugar, US", "M": "Sugar, world"}
        headings.update(softs)
        units.update(dict.fromkeys(softs, "($/kg)"))
        sheet = [
            row(4, {"A":"Updated on November 03, 2026"}),
            row(5, {"C":"Wheat, US HRW", "F":"Natural gas, Europe", "H":"Liquefied natural gas, Japan", **headings}),
            row(6, {"C":"($/mt)", "F":unit, "H":"($/mmbtu)", **units}),
            row(7, {"A":"2026M09", "C":"310", "F":"…", "H":"16.26"}),
            row(8, {"A":"2026M10", "C":"317", "F":"28.5", "H":"16.59",
                    "I":"5.75", "J":"7.4", "K":"4.2", "L":"0.71", "M":"0.43"}),
            row(9, {"A":"2026M12", "C":"400", "F":"35", "H":"20"}),
        ]
        book.writestr("xl/worksheets/sheet2.xml", "<worksheet><sheetData>"+"".join(sheet)+"</sheetData></worksheet>")
    return body.getvalue()


class PinkSheet(unittest.TestCase):
    def test_months_units_and_missing_observations(self):
        release, rows = monthly_prices(workbook(), date(2026, 1, 1), date(2026, 12, 2))
        self.assertEqual(release, "2026-11-03")
        self.assertEqual(rows["ttf"], [("2026-10-01", 28.5)])
        self.assertEqual(rows["wheat"], [("2026-09-01", 310), ("2026-10-01", 317)])
        self.assertEqual(rows["japan-lng"][-1], ("2026-10-01", 16.59))

    def test_softs_use_arabica_and_world_sugar_in_dollars_per_kg(self):
        _, rows = monthly_prices(workbook(), date(2026, 1, 1), date(2026, 12, 2))
        for key, value in {"coffee": 7.4, "cocoa": 5.75, "sugar": 0.43}.items():
            with self.subTest(key=key):
                self.assertEqual(rows[key], [("2026-10-01", value)])
                self.assertEqual(BENCHMARKS[key][3], "USD/kg")

    def test_changed_units_fail_the_snapshot(self):
        with self.assertRaisesRegex(ValueError, "changed source column"):
            monthly_prices(workbook("($/mt)"), date(2026, 1, 1), date(2026, 12, 2))
