"""Tests for the OR-Tools CP-SAT ShaadiSync solver."""

from pathlib import Path

from solver.models import (
    EventInput,
    Guest,
    Heater,
    Relationship,
    Table,
    Venue,
    load_event_from_dir,
)
from solver.solver import solve_event
from solver.validator import validate_plan

FIXTURE_400 = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "winter_wedding_400"


def test_small_optimize_respects_hard_rules_and_soft_order():
    venue = Venue(
        venue_id="v-small",
        heaters={"H1": Heater("H1", True), "H2": Heater("H2", True)},
        tables={
            "T1": Table("T1", 0, 0, "warm", 4, 2, True, "H1", True, True),
            "T2": Table("T2", 10, 0, "normal", 4, 0, True, "H2", True, True),
            "T3": Table("T3", 20, 0, "cold", 4, 0, True, None, True, True),
        },
    )
    guests = [
        Guest("G1", "F1", "confirmed", True, True, True, "G2", None, "not_arrived"),
        Guest("G2", "F1", "confirmed", False, True, False, None, None, "not_arrived"),
        Guest("G3", "F2", "confirmed", False, True, False, None, None, "not_arrived"),
        Guest("G4", "F2", "confirmed", False, True, False, None, None, "not_arrived"),
        Guest("G5", "F3", "confirmed", False, False, False, None, None, "not_arrived"),
        Guest("G6", "F3", "confirmed", False, False, False, None, None, "not_arrived"),
        Guest("G7", "F4", "cancelled", False, False, False, None, None, "not_arrived"),
    ]
    rels = [
        Relationship("G1", "G3", "conflict", True, 100),
        Relationship("G3", "G5", "friends", False, 5),
    ]
    plan = solve_event(EventInput(guests, venue, rels), time_limit_seconds=10, seed=42)
    assert plan["solver_status"] == "OPTIMAL"
    assert plan["validated"] is True
    assert "G7" not in plan["assignments"]
    # G1 & G2 share T1 (warm + wc + caregiver)
    assert plan["assignments"]["G1"] == "T1"
    assert plan["assignments"]["G2"] == "T1"
    # G3 & G4 avoid draught (must not be at cold T3)
    assert plan["metrics"]["unmet_avoid_draught"] == 0
    assert plan["assignments"]["G3"] != "T3"
    assert plan["assignments"]["G4"] != "T3"
    assert plan["assignments"]["G3"] != plan["assignments"]["G1"]
    assert validate_plan(EventInput(guests, venue, rels), plan["assignments"])["valid"] is True


def test_repair_minimizes_weighted_moves_on_heater_failure():
    venue = Venue(
        venue_id="v-repair",
        heaters={"H1": Heater("H1", False), "H2": Heater("H2", True)},
        tables={
            "T1": Table("T1", 0, 0, "warm", 4, 0, True, "H1", True, True),  # failed heater!
            "T2": Table("T2", 10, 0, "warm", 4, 0, True, "H2", True, True),
            "T3": Table("T3", 20, 0, "normal", 4, 0, True, None, True, True),
        },
    )
    guests = [
        Guest("G1", "F1", "confirmed", True, True, False, None, None, "seated"),       # must move off T1
        Guest("G2", "F2", "confirmed", False, False, False, None, None, "not_arrived"), # cheap to move (1)
        Guest("G3", "F3", "confirmed", False, False, False, None, None, "seated"),      # expensive to move (10)
        Guest("G4", "F4", "confirmed", False, False, False, None, None, "seated"),
        Guest("G5", "F5", "confirmed", False, False, False, None, None, "locked"),      # never moves
        Guest("G6", "F6", "confirmed", False, False, False, None, None, "seated"),
    ]
    prev = {"G1": "T1", "G2": "T2", "G3": "T2", "G4": "T2", "G5": "T2", "G6": "T3"}
    plan = solve_event(
        EventInput(guests, venue, [], previous_assignments=prev),
        mode="repair",
        time_limit_seconds=10,
        seed=42,
        previous_assignments=prev,
    )
    assert plan["solver_status"] == "OPTIMAL"
    assert plan["validated"] is True
    assert plan["assignments"]["G1"] == "T2"
    assert plan["assignments"]["G5"] == "T2"  # locked never moves
    assert plan["assignments"]["G3"] == "T2"  # seated stays
    assert plan["assignments"]["G4"] == "T2"  # seated stays
    assert plan["assignments"]["G2"] != "T2"  # not_arrived moves instead of seated
    assert plan["metrics"]["unmet_avoid_draught"] == 0
    assert plan["metrics"]["weighted_move_cost"] == 11  # G1 (10) + G2 (1)


def test_infeasible_returns_exact_shortage_report():
    venue = Venue(
        venue_id="v-short",
        heaters={"H1": Heater("H1", True)},
        tables={"T1": Table("T1", 0, 0, "warm", 4, 0, True, "H1", True, True)},
    )
    guests = [
        Guest("G1", "F1", "confirmed", True, False, True, None, None, "not_arrived"),
        Guest("G2", "F1", "confirmed", True, False, True, None, None, "not_arrived"),
    ]
    plan = solve_event(EventInput(guests, venue, []), time_limit_seconds=5)
    assert plan["solver_status"] == "INFEASIBLE"
    assert plan["validated"] is False
    assert plan["assignments"] == {}
    assert any("short 2 warm, wheelchair-accessible" in s["message"] for s in plan["shortages"])


def test_400_guest_synthetic_fixture_solves_and_validates():
    event = load_event_from_dir(FIXTURE_400)
    plan = solve_event(event, mode="optimize", time_limit_seconds=20, seed=42, num_workers=4)
    assert plan["solver_status"] in ("OPTIMAL", "FEASIBLE")
    assert plan["validated"] is True
    assert len(plan["assignments"]) == len(event.confirmed_guests)
    check = validate_plan(event, plan["assignments"])
    assert check["valid"] is True
