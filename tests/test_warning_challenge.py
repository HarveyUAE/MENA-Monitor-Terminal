"""Independent behavioural probes. All scenarios below are synthetic, not backtest results."""
import unittest
from scripts.early_warning import assess

NOW = "2027-01-02T01:00:00Z"
AT = "2027-01-02T00:30:00Z"
IDS = set("gulf hormuz iran iraq levant lebanon libya nile redsea sudan turkey".split())
ALERT = {"high", "critical"}


def reports(*titles, theatre="iran", **extra):
    return [dict({"title": title, "source": f"Desk {i}", "theatre": theatre,
                  "url": f"https://desk{i}.example.org/news/{i}", "grade": "B2",
                  "t": AT, "firstSeenAt": AT}, **extra)
            for i, title in enumerate(titles)]


def posture():
    return reports(
        "UK withdraws diplomats from Iran as fears rise of new US military strikes",
        "Israel on maximal alert as Trump weighs renewed strikes on Iran",
        "President authorizes airstrikes against Iran",
        "Iran closes its airspace amid fears of attack",
        "US fighter jets spotted over Iraq ahead of expected strikes on Iran")


def level(rows, key="iran"):
    return assess(rows, NOW)[key]["horizons"]["24h"]["level"]


class WarningChallenge(unittest.TestCase):
    def test_silence_is_uncertain(self):
        out = assess([], NOW)
        self.assertEqual(set(out), IDS)
        for k, row in out.items():
            self.assertFalse(row["active"], k)
            self.assertEqual(row["horizons"]["24h"]["level"], "insufficient", k)

    def test_constructive_control(self):
        rows = posture()
        self.assertIn(level(rows), ALERT)
        self.assertFalse(assess(rows, NOW)["iran"]["active"])

    def test_no_future_or_expired_alert(self):
        for change in ({"t": "2027-01-02T01:00:01Z"},
                       {"firstSeenAt": "2027-01-02T01:00:01Z"},
                       {"t": "2026-10-19T00:00:00Z"},
                       {"t": "unknown"}, {"firstSeenAt": "not-a-timestamp"}):
            with self.subTest(change=change):
                self.assertEqual(level([dict(x, **change) for x in posture()]), "insufficient")

    def test_timestamp_offsets(self):
        self.assertEqual(level([dict(x, t="2027-01-02T04:30:00+04:00") for x in posture()]),
                         level(posture()))

    def test_shared_attribution_cannot_establish_independence(self):
        for shared in ({"evidenceFamily": "Reuters"}, {"reportingOrigin": "Reuters"},
                       {"url": "https://one.example.org/live"}):
            with self.subTest(shared=shared):
                self.assertNotIn(level([dict(x, **shared) for x in posture()]), ALERT)

    def test_same_agency_across_distribution_channels(self):
        rows = [dict(x, source=["Reuters", "Reuters (via Google News)", "REUTERS"][i % 3])
                for i, x in enumerate(posture())]
        self.assertNotIn(level(rows), ALERT)

    def test_state_media_alone_cannot_confirm(self):
        self.assertNotIn(level([dict(x, label="state") for x in posture()]), ALERT)

    def test_question_or_retrospective_is_not_a_decision(self):
        for fmt in ("Last year, {}", "Is this true? {}?", "False report: {}",
                    "Officials deny reports that {}", "Military exercise simulates this scenario: {}"):
            with self.subTest(fmt=fmt):
                rows = [dict(x, title=fmt.format(x["title"])) for x in posture()]
                self.assertNotIn(level(rows), ALERT)
                self.assertFalse(assess(rows, NOW)["iran"]["active"])

    def test_no_cross_theatre_saturation(self):
        out = assess(posture(), NOW)
        for k in ("sudan", "libya", "nile", "turkey", "lebanon"):
            self.assertEqual(out[k]["horizons"]["24h"]["level"], "insufficient", k)

    def test_explicit_target_overrides_narrow_tag(self):
        self.assertIn(level([dict(x, theatre="iraq") for x in posture()]), ALERT)

    def test_duplicating_items_cannot_raise_severity(self):
        rows = posture()
        self.assertEqual(level(rows * 20), level(rows))
        self.assertEqual(level(list(reversed(rows))), level(rows))

    def test_no_false_activation_from_denials(self):
        rows = reports("US denies striking Iran", "No new strikes on Iran",
                       "Israel has not launched airstrikes on Iran", "US and Israel may strike Iran",
                       "Last year, US and Israel launched joint strikes against Iran",
                       "Could US and Israel launch airstrikes on Iran?")
        self.assertFalse(assess(rows, NOW)["iran"]["active"])

    def test_one_reassurance_cannot_erase_preparation(self):
        denial = dict(posture()[0], title="Trump says nothing imminent on Iran",
                      source="News", url="https://news.example.org/denial")
        self.assertIn(level([*posture(), denial]), ALERT)


    def test_one_evacuation_is_one_indicator(self):
        rows = reports("Iran orders embassy staff to evacuate", "Iran withdraws embassy staff")
        self.assertNotIn(level(rows), ALERT)

    def test_regular_drills_and_nonmilitary_uses(self):
        for rows in (
            reports("Iran closes airspace for annual drills", "Iran mobilizes troops for military exercises"),
            reports("Iran closes airspace for maintenance", "Iran approves strike by railway staff"),
            reports("Iran closes airspace for maintenance", "Iran withdraws diplomats over unpaid salaries"),
        ):
            with self.subTest(first=rows[0]["title"]):
                self.assertNotIn(level(rows), ALERT)

    def test_rejected_or_old_claims(self):
        for rows in (
            reports("In 2025 Israel launched airstrikes in Iran", "Two months ago, US launched attacks on Iran"),
            reports("Reports that Israel launched airstrikes on Iran are unfounded",
                    "Iran rejects claims US conducted attacks in Tehran"),
        ):
            with self.subTest(first=rows[0]["title"]):
                self.assertFalse(assess(rows, NOW)["iran"]["active"])

    def test_no_partisan_or_untraceable_alert(self):
        for flags in ({"label": "partisan"}, {"url": ""}, {"url": "javascript:void(0)"}):
            with self.subTest(flags=flags):
                self.assertNotIn(level([dict(x, **flags) for x in posture()]), ALERT)

    def test_denials_are_not_confirmation_or_indirect_intent(self):
        for title in ("Trump Says No Iran Attack Imminent", "Trump: No imminent US strikes on Iran",
                      "Middle East conflict: Trump says no ‘imminent’ strikes on Iran as Araghchi says nation ready for war"):
            rows = reports("Britain withdraws embassy staff from Iran",
                           "White House weighs attacks on Iran", title)
            for grade in ("C3", "B2"):
                rows[-1]["grade"] = grade
                with self.subTest(title=title, grade=grade):
                    self.assertNotIn(level(rows), ALERT)

    def test_defending_against_attack_is_not_authorization(self):
        rows = reports("Saudi Arabia vows to defend its people against missile, drone attacks",
                       "Britain withdraws diplomats from Saudi Arabia", theatre="gulf")
        self.assertNotIn(level(rows, "gulf"), ALERT)

    def test_airline_is_not_a_theatre(self):
        rows = reports("Emirates cancels flights to and from Beirut today following airport disruption",
                       theatre="lebanon")
        self.assertEqual(level(rows, "gulf"), "insufficient")

    def test_negated_arabic(self):
        rows = reports("لم يتم إغلاق المجال الجوي في إيران", "لا يوجد قرار بشن حملة ضد إيران")
        self.assertNotIn(level(rows), ALERT)

    def test_syria_in_lebanon_scope(self):
        rows = reports("Syria closes airspace ahead of expected invasion",
                       "US authorizes airstrikes against Damascus", theatre="iraq")
        self.assertIn(level(rows, "lebanon"), ALERT)


if __name__ == "__main__":
    unittest.main()
