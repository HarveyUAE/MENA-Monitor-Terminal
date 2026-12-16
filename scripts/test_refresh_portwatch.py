from datetime import datetime, timedelta, timezone
import json
import unittest

from refresh_portwatch import ROUTES, weekly, refresh

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)


def sample():
    return {"features": [
        {"attributes": {"portid": key, "portname": name, "n_total": i,
                        "date": (NOW.date()-timedelta(days=i)).isoformat()}}
        for key, name in ROUTES.items() for i in range(1, 17)]}


class PortWatch(unittest.TestCase):
    def test_same_window(self):
        payload = sample()
        payload["features"][0]["attributes"]["n_total"] = None
        result = weekly(payload, NOW.date())
        self.assertEqual(result["through"], "2026-12-14")
        for row in result["rows"]:
            self.assertEqual(row["current"], 35)
            self.assertEqual(row["prior"], 84)

    def test_zero_is_observed(self):
        payload = sample()
        payload["features"][0]["attributes"]["n_total"] = 0
        self.assertEqual(weekly(payload, NOW.date())["rows"][0]["current"], 27)

    def test_reject_duplicate_or_partial(self):
        payload = sample()
        payload["features"].append(payload["features"][0])
        with self.assertRaises(ValueError):
            weekly(payload, NOW.date())
        payload = sample()
        del payload["features"][6]
        with self.assertRaises(ValueError):
            weekly(payload, NOW.date())

    def test_preserve_prior(self):
        previous = weekly(sample(), NOW.date())
        for data in ({}, {"features": []}, {"features": sample()["features"][1:]}):
            result = refresh(previous, NOW, lambda _:json.dumps(data))
            self.assertFalse(result["ok"])
            self.assertEqual(result["through"], previous["through"])
            self.assertEqual(result["rows"], previous["rows"])
