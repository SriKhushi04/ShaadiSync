"""Tests for the independent plain-Python ShaadiSync validator."""

import ast
from pathlib import Path

from solver.models import EventInput, Guest, Heater, Relationship, Table, Venue
from solver.validator import validate_plan


def _base_event() -> EventInput:
    venue = Venue(
        venue_id="v-val",
        heaters={"H1": Heater("H1", True), "H2": Heater("H2", False)},
        tables={
            "T1": Table("T1", 0, 0, "warm", 3, 1, True, "H1", True, True),
            "T2": Table("T2", 10, 0, "warm", 3, 1, False, "H2", True, True),
            "T3": Table("T3", 20, 0, "cold", 3, 0, True, None, True, True),
        },
    )
    guests = [
        Guest("G1", "F1", "confirmed", True, True, True, "G2", "T1", "seated"),
        Guest("G2", "F1", "confirmed", False, False, False, None, None, "checked_in"),
        Guest("G3", "F2", "confirmed", False, True, False, None, None, "not_arrived"),
        Guest("G4", "F2", "confirmed", False, False, False, None, None, "locked"),
        Guest("G5", "F3", "cancelled", False, False, False, None, None, "not_arrived"),
    ]
    rels = [
        Relationship("G1", "G3", "conflict", True, 100),
        Relationship("G2", "G4", "friends", False, 5),
    ]
    return EventInput(guests, venue, rels)


def test_validator_has_no_ortools_or_solver_imports():
    src = (Path(__file__).resolve().parent.parent / "validator.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.lstrip(".").split(".")[0])
    assert "ortools" not in imported
    assert "solver" not in imported


def test_valid_plan_passes_and_computes_metrics():
    event = _base_event()
    assignments = {"G1": "T1", "G2": "T1", "G3": "T3", "G4": "T3"}
    res = validate_plan(event, assignments)
    assert res["valid"] is True
    assert res["errors"] == []
    m = res["metrics"]
    assert m["confirmed_guests"] == 4
    assert m["unmet_avoid_draught"] == 1  # G3 at cold T3
    assert m["family_splits"] == 0
    assert m["friend_pairs_satisfied"] == 0


def test_validator_catches_all_hard_violations():
    event = _base_event()
    bad_assignments = {
        "G1": "T2",  # broken heater + unverified wc + wrong locked_table
        "G2": "T3",  # caregiver split from G1
        "G3": "T2",  # conflict with G1
        "G4": "T2",
        "G5": "T3",  # cancelled guest must be excluded
    }
    res = validate_plan(event, bad_assignments)
    assert res["valid"] is False
    joined = "\n".join(res["errors"])
    assert "warm" in joined.lower()
    assert "wheelchair" in joined.lower()
    assert "locked_table" in joined
    assert "Caregiver" in joined
    assert "Conflict" in joined
    assert "Non-confirmed guest G5" in joined


def test_validator_catches_locked_state_move_in_repair_and_costs():
    event = _base_event()
    prev = {"G1": "T1", "G2": "T1", "G3": "T3", "G4": "T3"}
    moved = {"G1": "T1", "G2": "T1", "G3": "T1", "G4": "T2"}  # G3 conflict + G4 locked moved
    res = validate_plan(event, moved, mode="repair", previous_assignments=prev)
    assert res["valid"] is False
    assert any("Locked-state guest G4 moved" in e for e in res["errors"])
    assert res["metrics"]["moved_guests"] == 2
