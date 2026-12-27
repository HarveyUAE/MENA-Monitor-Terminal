"""Regression cases from a replay of the 27 December wire."""
from datetime import datetime, timezone
from itertools import permutations

import fetch_feeds as feed
from maritime_incidents import location_conflict, summary_matches

TRANSIT = "Tanker struck by unknown projectile while transiting Hormuz: UKMTO"
SAUDI = "Tanker struck by unknown projectile off Saudi Arabia"
GENERIC = "Tanker struck by unknown projectile, UKMTO reports"
NOW = datetime(2026, 12, 27, 10, tzinfo=timezone.utc)


def test_transit_and_coast_remain_separate_across_reused_ids_and_generic_bridges():
    for titles in permutations((TRANSIT, SAUDI, GENERIC)):
        rows = [dict(title=t, t=feed.iso(NOW), grade="B2", source=f"Source {i}", url=f"https://example.org/{i}",
                     theatre="hormuz", tag="Shipping", countries=["SA"], story="retained") for i,t in enumerate(titles)]
        clusters = feed.cluster_events(rows)
        assert not any({TRANSIT, SAUDI} <= {r["title"] for r in c["members"]} for c in clusters)
    assert location_conflict(TRANSIT, "Tanker struck near Al-Jubayl")
    assert not location_conflict(TRANSIT, "Tanker struck off Oman")
    assert not location_conflict(TRANSIT, "Tanker struck near Fujairah")
    assert not location_conflict(SAUDI, "Tanker bound for Hormuz struck by projectile")
    assert not location_conflict(SAUDI, "Iran considers closing the Strait of Hormuz")


def test_roundup_excerpt_is_not_evidence_for_the_incidental_tanker_reference():
    roundup = "Israeli strikes in Lebanon kill civilians as tensions escalate following a tanker attack near Saudi Arabia."
    crew = "All crew members safe after an incident northeast of Jubail, says UKMTO."
    assert not feed.usable_summary(roundup, SAUDI)
    assert not summary_matches(TRANSIT, crew, SAUDI)
    assert summary_matches(SAUDI, crew)
    assert not summary_matches(TRANSIT, crew)
    assert not summary_matches("Governor visits hospital", "Follow our live blog for the latest updates.")


def test_attack_reactions_and_running_totals_do_not_supply_false_corroboration():
    chad = "UAE condemns terrorist attack on military patrol in Chad"
    saudi = "UAE strongly condemns Houthi attack on Riyadh that killed two"
    assert feed.conflict(chad, saudi) and feed.conflict(saudi, chad)
    assert not feed.conflict(saudi, "UAE condemns Houthi attack on Saudi Arabia")
    toll = "Over 100 Palestinians killed since general took office"
    strike = "Israel kills Hezbollah military chief in first major attack since general took office"
    assert feed.conflict(toll, strike) and feed.conflict(strike, toll)
    assert not feed.conflict(strike, "Israel kills Hezbollah chief in first major strike since June")


def test_visiting_casualties_is_not_another_attack():
    for title in ("Photos: Riyadh deputy governor visits those injured in Houthi attack",
                  "Riyadh deputy emir visits hospitals to reassure health of people injured in Houthi attack"):
        assert feed.severity_of(title) <= 2
    assert feed.severity_of("Houthi missile attack kills two people and injures dozens in Riyadh") >= 4
    assert not feed.casualty_visit("Governor visits victims as death toll rises to ten")
    for title in ("Airstrike kills 12 as minister visits injured",
                  "Governor visits wounded as missile strike kills five in Riyadh",
                  "President visits hospital, 10 injured in bombing outside"):
        assert not feed.casualty_visit(title)
    assert not location_conflict(SAUDI, "Tanker bound for the Strait of Hormuz struck by projectile")


def test_explosion_dateline_does_not_hide_the_lead():
    title = "Four tankers explode in east and west of Strait of Hormuz"
    text = "TEHRAN, Dec. 16 (MNA) – The IRGC Navy reported fires aboard four oil tankers."
    lead = "Four oil tankers on fire in Strait of Hormuz"
    assert summary_matches(lead, text, title)
    assert location_conflict(title, SAUDI)
    assert not summary_matches(lead, "TEHRAN, Dec. 16 – Talks resumed. " + text, title)
