import unittest
from datetime import datetime, timezone

from fetch_feeds import conflict_windows


class ConflictWindowsTest(unittest.TestCase):
    def test_distinct_activity_and_boundaries(self):
        now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        event = {"origin": "iran", "key": "a", "tag": "Conflict"}
        events = [event, dict(event, key="b", offTheatre=True),
                  dict(event, key="c", origin=""), dict(event, key="d"),
                  dict(event, key="e", tag="Markets")]

        def report(hour, key="a"):
            return {"t": f"2026-01-01T{hour:02}:00:00Z", "eventKey": key, "tag": "Conflict"}

        rows = [report(6), report(7), report(8), report(12, "d"),
                report(0, "d"), report(13, "d"), report(8, "b"),
                report(8, "c"), report(8, "e"), report(8, "unknown"),
                dict(report(1, "d"), offTheatre=True), dict(report(1, "d"), t="bad"),
                dict(report(1, "d"), tag="Markets")]
        result = conflict_windows(rows, events, now)
        self.assertEqual(result["byTheatre"], {"iran": [["d", "a"], ["a"]]})
        self.assertEqual(result["asOf"], "2026-01-01T12:00:00Z")
        self.assertEqual(result["hours"], 6)
        self.assertEqual(conflict_windows([], events, now)["byTheatre"], {})


if __name__ == "__main__":
    unittest.main()
