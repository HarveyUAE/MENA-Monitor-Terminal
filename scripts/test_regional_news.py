"""Regional originals use the scheduled collector's URL, date and transport policy."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_feeds as f  # noqa: E402
import regional_news as r  # noqa: E402

NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)


def article(title, path, minutes=0):
    return {"title": title, "link": "https://www.lemonde.fr/" + path,
            "date": f.iso(NOW - timedelta(minutes=minutes))}


def replay(rows, blocked=()):
    def get(feed):
        if feed[0] == "Anadolu":
            raise TimeoutError()
        return feed, rows if feed[0] == "Le Monde" else [], ""
    return r.collect(NOW, get, f.to_utc, f.canonical_url, blocked=blocked)


class RegionalNews(unittest.TestCase):
    def test_mentions_in_original_script(self):
        for lang, title, place in (
            ("ar", "أسعار النفط ترتفع بعد استهداف سفينتين في مَضيق هُرمز", "Hormuz"),
            ("fa", "حمله به کشتی‌های تجاری در تنگه هرمز", "Hormuz"),
            ("tr", "İran ordusu: Hürmüz Boğazı’nda İHA düşürüldü", "Hormuz"),
            ("fr", "Explosion dans le port de Beyrouth", "Lebanon"),
            ("fr", "La France et l’Espagne signent un accord", None),
            ("fr", "Le ministre du sport inaugure un stade à Gaza", None),
            ("ar", "مصر تستضيف كأس العالم لكرة القدم بحضور وزير الرياضة", None),
            ("fa", "تیم ملی فوتبال ایران با حضور وزیر", None),
            ("tr", "Türkiye'de futbol takımı başbakan ile görüştü", None),
            ("tr", "Türkiye'de bu hafta sinemalar", None),
        ):
            with self.subTest(title=title):
                self.assertEqual(r.pick_place(title, lang), place)

    def test_source_health_dedup_and_preserved_titles(self):
        title = "Égypte et Syrie signent un accord"
        result = replay([article(title.upper() + ".", "a", 30), article("\u202e" + title, "b"),
                         article("Égypte et Syrie signent un autre accord", "b?utm_source=rss")])
        self.assertEqual([row["title"] for row in result["items"]], [title])
        health = {h["source"]: h for h in result["health"]}
        self.assertEqual(health["Le Monde"]["count"], 1)
        self.assertEqual(health["Anadolu"]["status"], "failed")
        self.assertEqual(health["RFI"]["status"], "quiet")

    def test_only_dated_originals_on_the_publishers_https_host(self):
        row = article("La trêve s’installe à Gaza", "a")
        links = ("http://www.lemonde.fr/a", "https://www.lemonde.fr.invalid/a",
                 "https://www.lemonde.fr@invalid.test/a", "javascript:alert(0)", "//www.lemonde.fr/a")
        rows = [dict(row, link=link) for link in links]
        rows += [dict(row, date=date) for date in ("", "invalid", f.iso(NOW + timedelta(seconds=1)),
                                                     f.iso(NOW - timedelta(hours=25)))]
        self.assertEqual(replay(rows)["items"], [])

    def test_holds_before_cap_and_count(self):
        rows = [article(f"Iran, accord sur {i} dossiers", f"{i}?utm_medium=test", i) for i in range(6)]
        result = replay(rows, blocked=["https://www.lemonde.fr/0#held"])
        self.assertEqual([x["url"][-1] for x in result["items"]], list("1234"))
        self.assertEqual(sum(h["count"] for h in result["health"]), 4)
        self.assertEqual(replay(rows[:1], blocked=["https://www.lemonde.fr/0"])["items"], [])

    def test_theatre_mapping_and_event_cross_links_preserve_evidence(self):
        self.assertEqual(r.theatre_for_place("Hormuz"), "hormuz")
        self.assertEqual(r.theatre_for_place("UAE"), "gulf")
        self.assertEqual(r.theatre_for_place("Lebanon"), "lebanon")
        result = replay([article("Explosion dans le port de Beyrouth", "lebanon-1")])
        self.assertEqual(result["items"][0]["theatre"], "lebanon")
        ev = {"key": "k1", "theatre": "lebanon", "evidence": {"independentCount": 1, "status": "reported"}}
        r.attach_to_events([ev], result)
        self.assertEqual(len(ev["regionalLinks"]), 1)
        self.assertEqual(ev["regionalLinks"][0]["lang"], "fr")
        self.assertEqual(ev["evidence"], {"independentCount": 1, "status": "reported"})

