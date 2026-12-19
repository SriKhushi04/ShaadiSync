"""Tests for ShaadiSync precheck shortage detection."""

from solver.models import EventInput, Guest, Heater, Relationship, Table, Venue
from solver.precheck import run_prechecks


def _guest(
    gid: str,
    family: str = "F1",
    rsvp: str = "confirmed",
    warmth: bool = False,
    draught: bool = False,
    wc: bool = False,
    caregiver: str | None = None,
    locked: str | None = None,
    arrival: str = "not_arrived",
) -> Guest:
    return Guest(gid, family, rsvp, warmth, draught, wc, caregiver, locked, arrival)


def _table(
    tid: str,
    zone: str = "warm",
    cap: int = 4,
    wc_slots: int = 0,
    verified: bool = True,
    heater: str | None = "H1",
    active: bool = True,
    approved: bool = True,
) -> Table:
    return Table(tid, 0.0, 0.0, zone, cap, wc_slots, verified, heater, active, approved)


def test_overlapping_warm_wheelchair_shortage_exact_message():
    venue = Venue(
        venue_id="v-test",
        heaters={"H1": Heater("H1", True), "H2": Heater("H2", True)},
        tables={
            "T1": _table("T1", zone="warm", cap=6, wc_slots=1, verified=True, heater="H1"),
            "T2": _table("T2", zone="normal", cap=6, wc_slots=4, verified=True, heater="H2"),
        },
    )
    guests = [
        _guest("G1", warmth=True, wc=True),
        _guest("G2", warmth=True, wc=True),
        _guest("G3", warmth=True, wc=True),
    ]
    res = run_prechecks(EventInput(guests, venue, []))
    assert res["feasible"] is False
    msgs = [s["message"] for s in res["shortages"]]
    assert any("short 2 warm, wheelchair-accessible" in m for m in msgs)


def test_unverified_route_and_broken_heater_reduce_supply():
    venue = Venue(
        venue_id="v-test",
        heaters={"H1": Heater("H1", False)},
        tables={
            "T1": _table("T1", zone="warm", cap=4, wc_slots=2, verified=False, heater="H1"),
        },
    )
    guests = [_guest("G1", warmth=True, wc=True)]
    res = run_prechecks(EventInput(guests, venue, []))
    assert res["feasible"] is False
    cats = {s["category"] for s in res["shortages"]}
    assert {"warm_capacity", "wheelchair_slots", "warm_wheelchair_slots"} <= cats


def test_wheelchair_slots_exceeding_capacity_flagged():
    venue = Venue(
        venue_id="v-test",
        heaters={"H1": Heater("H1", True)},
        tables={"T1": _table("T1", cap=2, wc_slots=3)},
    )
    res = run_prechecks(EventInput([], venue, []))
    assert res["feasible"] is False
    assert res["shortages"][0]["category"] == "invalid_table_slots"


def test_caregiver_unconfirmed_and_internal_conflict_caught():
    venue = Venue(
        venue_id="v-test",
        heaters={"H1": Heater("H1", True)},
        tables={"T1": _table("T1", cap=4)},
    )
    guests = [
        _guest("G1", caregiver="G2"),
        _guest("G2", rsvp="cancelled"),
        _guest("G3"),
        _guest("G4"),
    ]
    rels = [
        Relationship("G3", "G4", "caregiver", True, 100),
        Relationship("G3", "G4", "conflict", True, 100),
    ]
    res = run_prechecks(EventInput(guests, venue, rels))
    cats = {s["category"] for s in res["shortages"]}
    assert "caregiver_unconfirmed" in cats
    assert "caregiver_conflict" in cats


def test_locked_conflict_and_capacity_shortage():
    venue = Venue(
        venue_id="v-test",
        heaters={"H1": Heater("H1", True)},
        tables={"T1": _table("T1", cap=2)},
    )
    guests = [
        _guest("G1", locked="T1"),
        _guest("G2", locked="T1"),
        _guest("G3", locked="T1"),
    ]
    rels = [Relationship("G1", "G2", "conflict", True, 100)]
    res = run_prechecks(EventInput(guests, venue, rels))
    cats = {s["category"] for s in res["shortages"]}
    assert "total_capacity" in cats
    assert "locked_over_capacity" in cats
    assert "locked_conflict" in cats
