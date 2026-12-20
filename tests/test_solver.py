"""Comprehensive pytest suite for the ShaadiSync Python solver core."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from ortools.sat.python import cp_model
from pydantic import ValidationError

from datasets.generate import generate_dataset
from solver.diagnostics import run_diagnostics
from solver.handler import _run_payload
from solver.models import (
    EventInput,
    Guest,
    Heater,
    Relationship,
    Table,
    Venue,
    load_event_from_dir,
    load_event_from_payload,
)
from solver.solver import solve_event
from solver.validator import validate_plan

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASETS_DIR = REPO_ROOT / "datasets"


def _event_from_generated(**kwargs) -> EventInput:
    raw_guests, raw_venue, raw_rels = generate_dataset(**kwargs)
    guests = [
        Guest(
            guest_id=g["guest_id"],
            family_id=g["family_id"],
            rsvp=g["rsvp"],
            warmth_required=bool(g["warmth_required"]),
            avoid_draught=bool(g["avoid_draught"]),
            wheelchair_required=bool(g["wheelchair_required"]),
            caregiver_id=g["caregiver_id"] or None,
            locked_table=g["locked_table"] or None,
            arrival_state=g["arrival_state"],
        )
        for g in raw_guests
    ]
    venue = Venue.model_validate(raw_venue)
    rels = [Relationship.model_validate(r) for r in raw_rels]
    return EventInput(guests=guests, venue=venue, relationships=rels)


def _mini_venue() -> Venue:
    return Venue(
        venue_id="v-mini",
        heaters=[
            Heater(heater_id="H1", working=True),
            Heater(heater_id="H2", working=False),
        ],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="warm", capacity=4,
                wheelchair_slots=2, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="warm", capacity=4,
                wheelchair_slots=2, route_verified=False, draught_exposed=False,
                heater_id="H2", active=True, approved=True,
            ),
            Table(
                table_id="T3", x=20, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T4", x=30, y=0, zone="cold", capacity=4,
                wheelchair_slots=0, route_verified=False, draught_exposed=True,
                heater_id=None, active=True, approved=True,
            ),
            Table(
                table_id="T5", x=40, y=0, zone="warm", capacity=4,
                wheelchair_slots=2, route_verified=True, draught_exposed=False,
                heater_id="H1", active=False, approved=True,
            ),
        ],
    )


def _guest(
    gid: str,
    family_id: str = "F1",
    rsvp: str = "confirmed",
    warmth: bool = False,
    draught: bool = False,
    wc: bool = False,
    caregiver: str | None = None,
    locked: str | None = None,
    arrival: str = "not_arrived",
) -> Guest:
    return Guest(
        guest_id=gid,
        family_id=family_id,
        rsvp=rsvp,
        warmth_required=warmth,
        avoid_draught=draught,
        wheelchair_required=wc,
        caregiver_id=caregiver,
        locked_table=locked,
        arrival_state=arrival,
    )


# ---------------------------------------------------------------------------
# Validator independence check
# ---------------------------------------------------------------------------
def test_validator_and_diagnostics_have_no_ortools_imports():
    for filename in ("models.py", "diagnostics.py", "validator.py"):
        src = (REPO_ROOT / "solver" / filename).read_text(encoding="utf-8")
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.lstrip(".").split(".")[0])
        assert "ortools" not in imported, f"{filename} must not import ortools"
        assert "solver" not in imported, f"{filename} must not import solver.py"


# ---------------------------------------------------------------------------
# Feasible scenarios: 50, 100, and 400 guests
# ---------------------------------------------------------------------------
def test_feasible_50_guests():
    event = _event_from_generated(
        seed=11,
        venue_id="v-50",
        confirmed_guests=50,
        num_warm_tables=2,
        num_normal_tables=3,
        num_cold_tables=1,
        seats_per_table=10,
        target_families=10,
        target_conflicts=10,
        target_warm_guests=8,
        target_wc_users=4,
        target_warm_wc_users=2,
        warm_wc_slots=4,
        normal_wc_slots=4,
        target_caregiver_pairs=2,
        target_locked=2,
        target_friends=6,
    )
    res = solve_event(event, time_limit_seconds=15, seed=11)
    assert res.solver_status in ("OPTIMAL", "FEASIBLE")
    assert res.validated is True
    val = validate_plan(event, res.assignments)
    assert val["valid"] is True
    assert val["violations"] == []


def test_feasible_100_guests():
    event = _event_from_generated(
        seed=23,
        venue_id="v-100",
        confirmed_guests=100,
        num_warm_tables=3,
        num_normal_tables=6,
        num_cold_tables=2,
        seats_per_table=10,
        target_families=20,
        target_conflicts=20,
        target_warm_guests=15,
        target_wc_users=6,
        target_warm_wc_users=3,
        warm_wc_slots=4,
        normal_wc_slots=4,
        target_caregiver_pairs=4,
        target_locked=4,
        target_friends=12,
    )
    res = solve_event(event, time_limit_seconds=15, seed=23)
    assert res.solver_status in ("OPTIMAL", "FEASIBLE")
    assert res.validated is True
    val = validate_plan(event, res.assignments)
    assert val["valid"] is True
    assert val["violations"] == []


def test_feasible_400_guests_from_generated_dataset():
    event = load_event_from_dir(DATASETS_DIR)
    assert len(event.confirmed_guests) == 400
    assert len(event.venue.tables) == 42
    assert sum(1 for t in event.venue.tables if t.zone == "warm") == 10
    assert sum(1 for t in event.venue.tables if t.zone == "normal") == 22
    assert sum(1 for t in event.venue.tables if t.zone == "cold") == 10

    res = solve_event(event, time_limit_seconds=20, seed=42, num_workers=4)
    assert res.solver_status in ("OPTIMAL", "FEASIBLE")
    assert res.validated is True
    assert len(res.assignments) == 400
    val = validate_plan(event, res.assignments)
    assert val["valid"] is True
    assert val["violations"] == []


# ---------------------------------------------------------------------------
# Infeasible scenarios & diagnostics
# ---------------------------------------------------------------------------
def test_infeasible_421_guests_vs_420_seats():
    venue = Venue(
        venue_id="v-420",
        heaters=[Heater(heater_id="H1", working=True)],
        tables=[
            Table(
                table_id=f"T{i:02d}", x=i * 10, y=0, zone="normal", capacity=10,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            )
            for i in range(1, 43)
        ],
    )
    guests = [_guest(f"G{i:04d}", family_id=f"F{(i - 1) // 5 + 1:03d}") for i in range(1, 422)]
    event = EventInput(guests=guests, venue=venue)
    diag = run_diagnostics(event)
    assert diag["has_proven_shortage"] is True
    assert any(s.category == "total_capacity" and s.short_by == 1 for s in diag["shortages"])

    res = solve_event(event, time_limit_seconds=5, seed=42)
    assert res.solver_status == "INFEASIBLE"
    assert res.validated is False
    assert res.assignments == {}
    assert any("short 1 seat" in s.message for s in res.shortages)


def test_infeasible_insufficient_warm_wheelchair_positions():
    venue = Venue(
        venue_id="v-wwc",
        heaters=[Heater(heater_id="H1", working=True)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="warm", capacity=10,
                wheelchair_slots=2, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="normal", capacity=10,
                wheelchair_slots=4, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
        ],
    )
    guests = [_guest(f"G{i}", warmth=True, wc=True) for i in range(1, 5)]
    event = EventInput(guests=guests, venue=venue)
    res = solve_event(event, time_limit_seconds=5, seed=42)
    assert res.solver_status == "INFEASIBLE"
    assert res.validated is False
    assert any(
        "The venue is short 2 warm, wheelchair-accessible position(s)." == s.message
        for s in res.shortages
    )


# ---------------------------------------------------------------------------
# Individual hard constraint & Pydantic validation tests
# ---------------------------------------------------------------------------
def test_conflict_caregiver_and_locked_constraints():
    venue = _mini_venue()
    guests = [
        _guest("G1", family_id="F1", warmth=True, wc=True, caregiver="G2", locked="T1", arrival="seated"),
        _guest("G2", family_id="F1"),
        _guest("G3", family_id="F2", warmth=False, wc=False),
        _guest("G4", family_id="F2", warmth=False, wc=False),
        _guest("G5", family_id="F3", rsvp="cancelled"),
        _guest("G6", family_id="F3", rsvp="pending"),
    ]
    rels = [
        Relationship(a="G1", b="G3", type="conflict", mandatory=True, weight=100),
        Relationship(a="G3", b="G4", type="caregiver", mandatory=True, weight=100),
    ]
    event = EventInput(guests=guests, venue=venue, relationships=rels)
    res = solve_event(event, time_limit_seconds=10, seed=42)
    assert res.solver_status == "OPTIMAL"
    assert res.validated is True
    assert res.assignments["G1"] == "T1"
    assert res.assignments["G2"] == "T1"  # caregiver from guests.csv
    assert res.assignments["G3"] == res.assignments["G4"]  # caregiver from relationships.json
    assert res.assignments["G3"] != res.assignments["G1"]  # conflict
    assert "G5" not in res.assignments
    assert "G6" not in res.assignments


def test_invalid_locked_assignments_caught_by_diagnostics():
    venue = _mini_venue()
    guests = [
        _guest("G1", warmth=True, locked="T4"),      # cold table
        _guest("G2", locked="T5"),                    # inactive table
        _guest("G3", locked="T1"),
        _guest("G4", locked="T1"),
    ]
    rels = [Relationship(a="G3", b="G4", type="conflict", mandatory=True, weight=100)]
    event = EventInput(guests=guests, venue=venue, relationships=rels)
    diag = run_diagnostics(event)
    assert diag["has_proven_shortage"] is True
    cats = {s.category for s in diag["shortages"]}
    assert {"locked_warmth_violation", "locked_table_unavailable", "locked_conflict"} <= cats


def test_pydantic_rejects_duplicate_ids_and_bad_references():
    venue = _mini_venue()

    # Duplicate guest_id
    with pytest.raises(ValidationError, match="Duplicate guest_id"):
        EventInput(guests=[_guest("G1"), _guest("G1")], venue=venue)

    # Unknown caregiver_id
    with pytest.raises(ValidationError, match="unknown caregiver_id"):
        EventInput(guests=[_guest("G1", caregiver="G999")], venue=venue)

    # Unknown locked_table
    with pytest.raises(ValidationError, match="unknown locked_table"):
        EventInput(guests=[_guest("G1", locked="T999")], venue=venue)

    # Unknown relationship endpoint
    with pytest.raises(ValidationError, match="unknown guest"):
        EventInput(
            guests=[_guest("G1")],
            venue=venue,
            relationships=[Relationship(a="G1", b="G999", type="conflict", mandatory=True, weight=1)],
        )

    # Missing draught_exposed in venue table
    with pytest.raises(ValidationError):
        Table.model_validate({
            "table_id": "T1", "x": 0, "y": 0, "zone": "warm", "capacity": 4,
            "wheelchair_slots": 0, "route_verified": True,
            "heater_id": "H1", "active": True, "approved": True,
        })

    # Duplicate table_id & wheelchair_slots > capacity & unknown heater_id
    with pytest.raises(ValidationError, match="Duplicate table_id"):
        Venue(
            venue_id="v-dup",
            heaters=[Heater(heater_id="H1", working=True)],
            tables=[
                Table(
                    table_id="T1", x=0, y=0, zone="warm", capacity=4,
                    wheelchair_slots=0, route_verified=True, draught_exposed=False,
                    heater_id="H1", active=True, approved=True,
                ),
                Table(
                    table_id="T1", x=10, y=0, zone="normal", capacity=4,
                    wheelchair_slots=0, route_verified=True, draught_exposed=False,
                    heater_id="H1", active=True, approved=True,
                ),
            ],
        )

    with pytest.raises(ValidationError, match="cannot exceed capacity"):
        Table(
            table_id="T1", x=0, y=0, zone="warm", capacity=2,
            wheelchair_slots=3, route_verified=True, draught_exposed=False,
            heater_id="H1", active=True, approved=True,
        )

    with pytest.raises(ValidationError, match="unknown heater_id"):
        Venue(
            venue_id="v-bad-h",
            heaters=[],
            tables=[
                Table(
                    table_id="T1", x=0, y=0, zone="warm", capacity=4,
                    wheelchair_slots=0, route_verified=True, draught_exposed=False,
                    heater_id="H_MISSING", active=True, approved=True,
                ),
            ],
        )


def test_avoid_draught_counts_draught_exposed_and_failed_heater():
    venue = _mini_venue()
    guests = [
        _guest("G1", family_id="F1", draught=True),
        _guest("G2", family_id="F2", draught=True),
    ]
    event = EventInput(guests=guests, venue=venue)
    # G1 at T4 (draught_exposed=True), G2 at T2 (heater H2 working=False)
    val = validate_plan(event, {"G1": "T4", "G2": "T2"})
    assert val["valid"] is True
    assert val["metrics"]["unmet_avoid_draught"] == 2


# ---------------------------------------------------------------------------
# Validator corruption detection tests
# ---------------------------------------------------------------------------
def test_validator_detects_deliberate_corruptions():
    venue = _mini_venue()
    guests = [
        _guest("G1", family_id="F1", warmth=True, wc=True, caregiver="G2", locked="T1"),
        _guest("G2", family_id="F1"),
        _guest("G3", family_id="F2"),
        _guest("G4", family_id="F3", rsvp="cancelled"),
    ]
    rels = [Relationship(a="G1", b="G3", type="conflict", mandatory=True, weight=100)]
    event = EventInput(guests=guests, venue=venue, relationships=rels)

    # Corrupt everything at once
    corrupted = {
        "G1": "T2",  # failed heater, unverified route, wrong locked_table
        "G2": "T5",  # split caregiver, inactive table
        "G3": "T2",  # conflict with G1
        "G4": "T3",  # cancelled guest assigned
    }
    res = validate_plan(event, corrupted)
    assert res["valid"] is False
    text = "\n".join(res["violations"])
    assert "Warmth-required guest G1" in text
    assert "Wheelchair-required guest G1" in text
    assert "Locked guest G1" in text
    assert "Mandatory caregiver pair (G1, G2)" in text
    assert "unusable table T5" in text
    assert "Conflict pair (G1, G3)" in text
    assert "Non-confirmed guest G4" in text

    # Missing confirmed guest
    missing = validate_plan(event, {"G1": "T1", "G2": "T1"})
    assert missing["valid"] is False
    assert any("G3 has no table assignment" in v for v in missing["violations"])


# ---------------------------------------------------------------------------
# CP-SAT status handling: UNKNOWN and MODEL_INVALID are NOT INFEASIBLE
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("raw_status,expected", [
    (cp_model.UNKNOWN, "UNKNOWN"),
    (cp_model.MODEL_INVALID, "MODEL_INVALID"),
])
def test_unknown_and_model_invalid_never_reported_as_infeasible(raw_status, expected):
    venue = _mini_venue()
    event = EventInput(guests=[_guest("G1")], venue=venue)
    with patch.object(cp_model.CpSolver, "Solve", return_value=raw_status):
        res = solve_event(event, time_limit_seconds=5, seed=42)
    assert res.solver_status == expected
    assert res.solver_status != "INFEASIBLE"
    assert res.validated is False
    assert res.assignments == {}


# ---------------------------------------------------------------------------
# Optimization lexicographic preference tests
# ---------------------------------------------------------------------------
def test_optimize_prefers_draught_then_family_then_friends():
    venue = Venue(
        venue_id="v-lex",
        heaters=[Heater(heater_id="H1", working=True)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="normal", capacity=2,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="normal", capacity=2,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T3", x=20, y=0, zone="cold", capacity=2,
                wheelchair_slots=0, route_verified=True, draught_exposed=True,
                heater_id=None, active=True, approved=True,
            ),
        ],
    )
    guests = [
        _guest("G1", family_id="F1", draught=True),
        _guest("G2", family_id="F1", draught=True),
        _guest("G3", family_id="F2", draught=False),
        _guest("G4", family_id="F2", draught=False),
    ]
    # Huge friend weight tries to pull G1 away from family/shelter — must NOT beat higher phases
    rels = [
        Relationship(a="G1", b="G3", type="friends", mandatory=False, weight=1000),
    ]
    event = EventInput(guests=guests, venue=venue, relationships=rels)
    res = solve_event(event, time_limit_seconds=10, seed=42)
    assert res.solver_status == "OPTIMAL"
    assert res.validated is True
    assert res.metrics["unmet_avoid_draught"] == 0
    assert res.metrics["family_splits"] == 0
    assert res.assignments["G1"] == res.assignments["G2"]
    assert res.assignments["G3"] == res.assignments["G4"]
    assert res.assignments["G1"] != "T3"


# ---------------------------------------------------------------------------
# Repair mode tests
# ---------------------------------------------------------------------------
def test_repair_late_rsvp_reports_newly_seated_and_zero_moves():
    venue = _mini_venue()
    base_guests = [
        _guest("G1", family_id="F1", warmth=True, wc=True, arrival="seated"),
        _guest("G2", family_id="F1", arrival="checked_in"),
    ]
    base_event = EventInput(guests=base_guests, venue=venue)
    base_res = solve_event(base_event, time_limit_seconds=10, seed=42)
    assert base_res.validated is True

    updated_guests = base_guests + [
        _guest("G3", family_id="F1", warmth=True, draught=True, arrival="not_arrived"),
    ]
    rep_event = EventInput(guests=updated_guests, venue=venue, input_version=2)
    rep_res = solve_event(
        rep_event,
        time_limit_seconds=10,
        seed=42,
        mode="repair",
        previous_assignments=base_res.assignments,
    )
    assert rep_res.solver_status == "OPTIMAL"
    assert rep_res.validated is True
    assert rep_res.metrics["moved_guests"] == 0
    assert rep_res.metrics["weighted_move_cost"] == 0
    assert rep_res.metrics["newly_seated_guest_ids"] == ["G3"]
    assert rep_res.metrics["newly_seated_count"] == 1
    assert rep_res.assignments["G3"] == "T1"


def test_repair_heater_failure_and_arrival_state_move_costs():
    # T1 has failed heater H2; G1 (warmth_required, seated) must move to T2 (warm, working H1).
    # T2 is full with G2 (not_arrived=1), G3 (checked_in=5), G4 (seated=10), G5 (locked).
    # Only G2 (cost 1) should be displaced to T3 so weighted move cost is minimal (10 + 1 = 11).
    venue = Venue(
        venue_id="v-move-cost",
        heaters=[Heater(heater_id="H1", working=True), Heater(heater_id="H2", working=False)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="warm", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H2", active=True, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="warm", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T3", x=20, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
        ],
    )
    guests = [
        _guest("G1", family_id="F1", warmth=True, arrival="seated"),
        _guest("G2", family_id="F2", arrival="not_arrived"),
        _guest("G3", family_id="F3", arrival="checked_in"),
        _guest("G4", family_id="F4", arrival="seated"),
        _guest("G5", family_id="F5", arrival="locked"),
    ]
    prev = {"G1": "T1", "G2": "T2", "G3": "T2", "G4": "T2", "G5": "T2"}
    event = EventInput(guests=guests, venue=venue, input_version=2)
    res = solve_event(
        event, time_limit_seconds=10, seed=42, mode="repair", previous_assignments=prev
    )
    assert res.solver_status == "OPTIMAL"
    assert res.validated is True
    assert res.assignments["G1"] == "T2"
    assert res.assignments["G5"] == "T2"
    assert res.assignments["G4"] == "T2"
    assert res.assignments["G3"] == "T2"
    assert res.assignments["G2"] != "T2"  # G2 (cost 1) displaced instead of checked_in/seated/locked
    assert res.metrics["moved_guests"] == 2
    assert res.metrics["moved_guest_ids"] == ["G1", "G2"]
    assert res.metrics["weighted_move_cost"] == 11


def test_repair_table_removal_active_false_and_deleted_table():
    venue = Venue(
        venue_id="v-rm",
        heaters=[Heater(heater_id="H1", working=True)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=False, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
        ],
    )
    guests = [
        _guest("G1", family_id="F1", arrival="checked_in"),
        _guest("G2", family_id="F2", arrival="seated"),
    ]
    # G1 was at deactivated T1; G2 was at completely deleted T_OLD
    prev = {"G1": "T1", "G2": "T_OLD"}
    event = EventInput(guests=guests, venue=venue)
    res = solve_event(event, time_limit_seconds=10, seed=42, mode="repair", previous_assignments=prev)
    assert res.solver_status == "OPTIMAL"
    assert res.validated is True
    assert res.assignments == {"G1": "T2", "G2": "T2"}
    assert res.metrics["weighted_move_cost"] == 15  # 5 + 10
    assert res.metrics["moved_guest_ids"] == ["G1", "G2"]


def test_repair_locked_guest_unusable_table_is_infeasible_not_moved():
    venue = Venue(
        venue_id="v-locked-fail",
        heaters=[Heater(heater_id="H1", working=True), Heater(heater_id="H2", working=False)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="warm", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H2", active=True, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="warm", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T3", x=20, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=False, approved=True,
            ),
        ],
    )
    guests = [
        _guest("G1", warmth=True, arrival="locked"),  # locked at T1 whose heater H2 failed
        _guest("G2", arrival="locked"),               # locked at deactivated T3
    ]
    prev = {"G1": "T1", "G2": "T3"}
    event = EventInput(guests=guests, venue=venue)
    res = solve_event(event, time_limit_seconds=10, seed=42, mode="repair", previous_assignments=prev)
    assert res.solver_status == "INFEASIBLE"
    assert res.validated is False
    assert res.metrics["solver"]["infeasibility_source"] == "diagnostics"
    cats = {s.category for s in res.shortages}
    assert {"locked_warmth_violation", "locked_table_unavailable"} <= cats


def test_repair_prioritizes_minimal_moves_over_avoid_draught():
    # G1 has avoid_draught=True and is already seated (cost=10) at draught-exposed T1.
    # T2 is sheltered with room. In repair mode, minimizing weighted moves comes BEFORE
    # avoid_draught, so G1 stays at T1 (cost 0, unmet_avoid_draught 1).
    venue = Venue(
        venue_id="v-prio",
        heaters=[Heater(heater_id="H1", working=True)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=True,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
        ],
    )
    event = EventInput(guests=[_guest("G1", draught=True, arrival="seated")], venue=venue)
    res = solve_event(
        event, time_limit_seconds=10, seed=42, mode="repair", previous_assignments={"G1": "T1"}
    )
    assert res.solver_status == "OPTIMAL"
    assert res.validated is True
    assert res.assignments["G1"] == "T1"
    assert res.metrics["weighted_move_cost"] == 0
    assert res.metrics["unmet_avoid_draught"] == 1


def test_repair_locked_table_conflicts_with_previous_locked_state():
    venue = _mini_venue()
    event = EventInput(guests=[_guest("G1", locked="T1", arrival="locked")], venue=venue)
    res = solve_event(
        event, time_limit_seconds=5, seed=42, mode="repair", previous_assignments={"G1": "T3"}
    )
    assert res.solver_status == "INFEASIBLE"
    assert any(s.category == "locked_conflict_with_previous" for s in res.shortages)


# ---------------------------------------------------------------------------
# Combinatorial CP-SAT infeasibility vs diagnostics precheck
# ---------------------------------------------------------------------------
def test_combinatorial_infeasibility_reported_as_cp_sat_not_precheck():
    # 3 guests, 2 tables (plenty of seats!), triangle of conflicts -> impossible by pigeonhole
    # but passes every simple capacity/locked/caregiver precheck.
    venue = Venue(
        venue_id="v-k3",
        heaters=[Heater(heater_id="H1", working=True)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
            Table(
                table_id="T2", x=10, y=0, zone="normal", capacity=4,
                wheelchair_slots=0, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
        ],
    )
    guests = [_guest("G1"), _guest("G2"), _guest("G3")]
    rels = [
        Relationship(a="G1", b="G2", type="conflict", mandatory=True, weight=100),
        Relationship(a="G2", b="G3", type="conflict", mandatory=True, weight=100),
        Relationship(a="G1", b="G3", type="conflict", mandatory=True, weight=100),
    ]
    event = EventInput(guests=guests, venue=venue, relationships=rels)
    diag = run_diagnostics(event)
    assert diag["has_proven_shortage"] is False

    res = solve_event(event, time_limit_seconds=5, seed=42)
    assert res.solver_status == "INFEASIBLE"
    assert res.validated is False
    assert res.metrics["solver"]["infeasibility_source"] == "cp_sat"
    assert any(s.category == "cp_sat_infeasible" and s.necessary is False for s in res.shortages)


# ---------------------------------------------------------------------------
# Corrupted solver assignment never published as validated
# ---------------------------------------------------------------------------
def test_solver_never_publishes_if_independent_validation_fails():
    venue = _mini_venue()
    event = EventInput(guests=[_guest("G1", locked="T1")], venue=venue)
    fake_bad_validation = {
        "valid": False,
        "violations": ["Simulated validator failure"],
        "metrics": {"venue_id": "v-mini"},
    }
    with patch("solver.solver.validate_plan", return_value=fake_bad_validation):
        res = solve_event(event, time_limit_seconds=5, seed=42)
    assert res.validated is False
    assert res.solver_status == "MODEL_INVALID"
    assert res.assignments == {}
    assert "Simulated validator failure" in res.validation_errors


# ---------------------------------------------------------------------------
# Handler & payload serialization tests (optimize, repair, error handling)
# ---------------------------------------------------------------------------
def test_handler_payload_optimize_repair_and_error_cases():
    payload = {
        "guests_csv": "\n".join([
            "guest_id,family_id,rsvp,warmth_required,avoid_draught,wheelchair_required,caregiver_id,locked_table,arrival_state",
            "G1,F1,confirmed,true,true,true,G2,T1,seated",
            "G2,F1,confirmed,false,false,false,,,checked_in",
            "G3,F2,cancelled,false,false,false,,,not_arrived",
        ]),
        "venue": _mini_venue().model_dump(),
        "relationships": [],
        "input_version": 2,
        "plan_version": 3,
        "mode": "optimize",
        "time_limit_seconds": 5,
        "seed": 42,
    }
    ev, prev = load_event_from_payload(payload)
    assert ev.input_version == 2
    assert prev is None

    opt_out = _run_payload(payload)
    assert opt_out["solver_status"] == "OPTIMAL"
    assert opt_out["validated"] is True
    assert opt_out["input_version"] == 2
    assert opt_out["plan_version"] == 3
    assert set(opt_out["assignments"].keys()) == {"G1", "G2"}

    # Repair via CLI stdin (exact invocation shape used by api/src/solverRunner.js)
    rep_payload = {
        **payload,
        "mode": "repair",
        "plan_version": 4,
        "previous_assignments": opt_out["assignments"],
    }
    proc = subprocess.run(
        [sys.executable, "-m", "solver.handler", "--payload-json", "-"],
        input=json.dumps(rep_payload),
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    rep_out = json.loads(proc.stdout)
    assert rep_out["solver_status"] == "OPTIMAL"
    assert rep_out["validated"] is True
    assert rep_out["metrics"]["moved_guests"] == 0

    # Repair missing previous_assignments returns structured error
    bad_rep = _run_payload({**payload, "mode": "repair"})
    assert bad_rep["validated"] is False
    assert bad_rep["solver_status"] == "MODEL_INVALID"
    assert "previous_assignments" in bad_rep["error"]

    # Invalid JSON via CLI returns structured JSON error (exit 0 for Node runner parsing)
    bad_json_proc = subprocess.run(
        [sys.executable, "-m", "solver.handler", "--payload-json", "-"],
        input="{not valid json",
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert bad_json_proc.returncode == 0
    bad_json_out = json.loads(bad_json_proc.stdout)
    assert bad_json_out["validated"] is False
    assert bad_json_out["solver_status"] == "MODEL_INVALID"
    assert "Invalid JSON" in bad_json_out["error"]

    # Missing draught_exposed returns structured validation error
    bad_venue = _mini_venue().model_dump()
    del bad_venue["tables"][0]["draught_exposed"]
    bad_venue_out = _run_payload({**payload, "venue": bad_venue})
    assert bad_venue_out["validated"] is False
    assert bad_venue_out["solver_status"] == "MODEL_INVALID"
    assert any("draught_exposed" in e for e in bad_venue_out["validation_errors"])


def test_repair_cancellation_frees_seat_and_flags_orphaned_caregiver():
    venue = Venue(
        venue_id="v-cancel",
        heaters=[Heater(heater_id="H1", working=True)],
        tables=[
            Table(
                table_id="T1", x=0, y=0, zone="warm", capacity=2,
                wheelchair_slots=1, route_verified=True, draught_exposed=False,
                heater_id="H1", active=True, approved=True,
            ),
        ],
    )
    # Initial: G1 (seated, locked) + G2 (checked_in) fill T1 (2/2 seats)
    ev1 = EventInput(
        guests=[
            _guest("G1", family_id="F1", arrival="locked"),
            _guest("G2", family_id="F2", arrival="checked_in"),
        ],
        venue=venue,
    )
    opt = solve_event(ev1, time_limit_seconds=5, seed=42)
    assert opt.validated is True
    assert set(opt.assignments) == {"G1", "G2"}

    # G2 cancels and late RSVP G3 confirms -> G3 takes freed seat with 0 moves
    ev2 = EventInput(
        guests=[
            _guest("G1", family_id="F1", arrival="locked"),
            _guest("G2", family_id="F2", rsvp="cancelled", arrival="checked_in"),
            _guest("G3", family_id="F3", rsvp="confirmed", arrival="not_arrived"),
        ],
        venue=venue,
        input_version=2,
    )
    rep = solve_event(
        ev2, time_limit_seconds=5, seed=42, mode="repair", previous_assignments=opt.assignments
    )
    assert rep.validated is True
    assert rep.solver_status == "OPTIMAL"
    assert set(rep.assignments) == {"G1", "G3"}
    assert rep.assignments["G1"] == opt.assignments["G1"]
    assert rep.metrics["moved_guests"] == 0
    assert rep.metrics["weighted_move_cost"] == 0
    assert rep.metrics["newly_seated_guest_ids"] == ["G3"]

    # If a confirmed guest still depends on a cancelled caregiver, repair is INFEASIBLE
    ev_orphan = EventInput(
        guests=[
            _guest("G1", family_id="F1", caregiver="G2", arrival="seated"),
            _guest("G2", family_id="F2", rsvp="cancelled", arrival="checked_in"),
        ],
        venue=venue,
        input_version=3,
    )
    bad_rep = solve_event(
        ev_orphan, time_limit_seconds=5, seed=42, mode="repair", previous_assignments=opt.assignments
    )
    assert bad_rep.validated is False
    assert bad_rep.solver_status == "INFEASIBLE"
    assert bad_rep.shortages


