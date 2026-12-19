"""Plain-Python data models and parsers for ShaadiSync.

This module intentionally has zero OR-Tools dependencies so precheck.py
and validator.py stay completely independent from the solver.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

VALID_ZONES = frozenset({"warm", "normal", "cold"})
VALID_RSVP = frozenset({"confirmed", "cancelled", "pending"})
VALID_ARRIVAL = frozenset({"not_arrived", "checked_in", "seated", "locked"})
VALID_REL_TYPES = frozenset({"conflict", "caregiver", "friends"})
MOVE_COSTS = {
    "not_arrived": 1,
    "checked_in": 5,
    "seated": 10,
}


def parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n", ""}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


@dataclass(frozen=True)
class Guest:
    guest_id: str
    family_id: str
    rsvp: str
    warmth_required: bool
    avoid_draught: bool
    wheelchair_required: bool
    caregiver_id: str | None
    locked_table: str | None
    arrival_state: str

    @property
    def is_confirmed(self) -> bool:
        return self.rsvp == "confirmed"

    @property
    def is_locked_state(self) -> bool:
        return bool(self.locked_table) or self.arrival_state == "locked"


@dataclass(frozen=True)
class Heater:
    heater_id: str
    working: bool


@dataclass(frozen=True)
class Table:
    table_id: str
    x: float
    y: float
    zone: str
    capacity: int
    wheelchair_slots: int
    route_verified: bool
    heater_id: str | None
    active: bool
    approved: bool


@dataclass(frozen=True)
class Venue:
    venue_id: str
    heaters: dict[str, Heater]
    tables: dict[str, Table]

    def heater_working(self, table: Table) -> bool:
        if not table.heater_id:
            return False
        heater = self.heaters.get(table.heater_id)
        return bool(heater and heater.working)

    def is_table_usable(self, table: Table) -> bool:
        return table.active and table.approved and table.capacity > 0

    def is_table_warm_working(self, table: Table) -> bool:
        return (
            self.is_table_usable(table)
            and table.zone == "warm"
            and self.heater_working(table)
        )

    def verified_wheelchair_slots(self, table: Table) -> int:
        if not self.is_table_usable(table) or not table.route_verified:
            return 0
        return max(0, min(table.wheelchair_slots, table.capacity))

    def is_table_draughty(self, table: Table) -> bool:
        if table.zone == "cold":
            return True
        if table.heater_id and table.heater_id in self.heaters:
            if not self.heaters[table.heater_id].working:
                return True
        return False


@dataclass(frozen=True)
class Relationship:
    a: str
    b: str
    type: str
    mandatory: bool
    weight: int


@dataclass(frozen=True)
class EventInput:
    guests: list[Guest]
    venue: Venue
    relationships: list[Relationship]
    input_version: int = 1
    previous_assignments: dict[str, str] | None = None

    @property
    def confirmed_guests(self) -> list[Guest]:
        return [g for g in self.guests if g.is_confirmed]

    @property
    def guest_map(self) -> dict[str, Guest]:
        return {g.guest_id: g for g in self.guests}


def parse_guests_csv(csv_text: str) -> list[Guest]:
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    required = {
        "guest_id",
        "family_id",
        "rsvp",
        "warmth_required",
        "avoid_draught",
        "wheelchair_required",
        "caregiver_id",
        "locked_table",
        "arrival_state",
    }
    if not reader.fieldnames:
        raise ValueError("guests.csv is empty or missing header row")
    missing = required - {name.strip() for name in reader.fieldnames}
    if missing:
        raise ValueError(f"guests.csv missing required columns: {sorted(missing)}")

    guests: list[Guest] = []
    for row in reader:
        gid = (row.get("guest_id") or "").strip()
        if not gid:
            continue
        rsvp = (row.get("rsvp") or "").strip().lower()
        if rsvp not in VALID_RSVP:
            raise ValueError(f"Invalid rsvp={rsvp!r} for guest {gid}")
        arrival = (row.get("arrival_state") or "not_arrived").strip().lower()
        if arrival not in VALID_ARRIVAL:
            raise ValueError(f"Invalid arrival_state={arrival!r} for guest {gid}")
        caregiver = (row.get("caregiver_id") or "").strip() or None
        locked = (row.get("locked_table") or "").strip() or None
        guests.append(
            Guest(
                guest_id=gid,
                family_id=(row.get("family_id") or "").strip() or gid,
                rsvp=rsvp,
                warmth_required=parse_bool(row.get("warmth_required")),
                avoid_draught=parse_bool(row.get("avoid_draught")),
                wheelchair_required=parse_bool(row.get("wheelchair_required")),
                caregiver_id=caregiver,
                locked_table=locked,
                arrival_state=arrival,
            )
        )
    return guests


def parse_venue(data: dict) -> Venue:
    venue_id = str(data.get("venue_id") or "").strip()
    if not venue_id:
        raise ValueError("venue.json missing required venue_id")

    heaters: dict[str, Heater] = {}
    for h in data.get("heaters", []):
        hid = str(h.get("heater_id") or "").strip()
        if not hid:
            raise ValueError("heater missing heater_id")
        if hid in heaters:
            raise ValueError(f"Duplicate heater_id: {hid}")
        heaters[hid] = Heater(heater_id=hid, working=parse_bool(h.get("working")))

    tables: dict[str, Table] = {}
    for t in data.get("tables", []):
        tid = str(t.get("table_id") or "").strip()
        if not tid:
            raise ValueError("table missing table_id")
        if tid in tables:
            raise ValueError(f"Duplicate table_id: {tid}")
        zone = str(t.get("zone") or "").strip().lower()
        if zone not in VALID_ZONES:
            raise ValueError(f"Invalid zone={zone!r} for table {tid}")
        capacity = int(t.get("capacity", 0))
        wc_slots = int(t.get("wheelchair_slots", 0))
        if capacity < 0:
            raise ValueError(f"Negative capacity for table {tid}")
        if wc_slots < 0:
            raise ValueError(f"Negative wheelchair_slots for table {tid}")
        heater_id = t.get("heater_id")
        heater_id = str(heater_id).strip() if heater_id else None
        tables[tid] = Table(
            table_id=tid,
            x=float(t.get("x", 0)),
            y=float(t.get("y", 0)),
            zone=zone,
            capacity=capacity,
            wheelchair_slots=wc_slots,
            route_verified=parse_bool(t.get("route_verified")),
            heater_id=heater_id,
            active=parse_bool(t.get("active", True)),
            approved=parse_bool(t.get("approved", True)),
        )

    return Venue(venue_id=venue_id, heaters=heaters, tables=tables)


def parse_relationships(items: Iterable[dict]) -> list[Relationship]:
    rels: list[Relationship] = []
    for item in items:
        a = str(item.get("a") or "").strip()
        b = str(item.get("b") or "").strip()
        rtype = str(item.get("type") or "").strip().lower()
        if not a or not b:
            raise ValueError("relationship missing endpoint a or b")
        if rtype not in VALID_REL_TYPES:
            raise ValueError(f"Invalid relationship type={rtype!r} for ({a}, {b})")
        mandatory = parse_bool(item.get("mandatory", rtype != "friends"))
        weight = int(item.get("weight", 1))
        rels.append(Relationship(a=a, b=b, type=rtype, mandatory=mandatory, weight=weight))
    return rels


def load_event_from_dir(
    data_dir: Path,
    input_version: int = 1,
    previous_assignments: dict[str, str] | None = None,
) -> EventInput:
    guests = parse_guests_csv((data_dir / "guests.csv").read_text(encoding="utf-8"))
    venue = parse_venue(json.loads((data_dir / "venue.json").read_text(encoding="utf-8")))
    relationships = parse_relationships(
        json.loads((data_dir / "relationships.json").read_text(encoding="utf-8"))
    )
    return EventInput(
        guests=guests,
        venue=venue,
        relationships=relationships,
        input_version=input_version,
        previous_assignments=previous_assignments,
    )


def load_event_from_payload(payload: dict) -> EventInput:
    guests = parse_guests_csv(payload["guests_csv"])
    venue = parse_venue(payload["venue"])
    relationships = parse_relationships(payload.get("relationships", []))
    prev = payload.get("previous_assignments")
    return EventInput(
        guests=guests,
        venue=venue,
        relationships=relationships,
        input_version=int(payload.get("input_version", 1)),
        previous_assignments=dict(prev) if isinstance(prev, dict) else None,
    )


def extract_caregiver_pairs(event: EventInput) -> list[tuple[str, str]]:
    """Deduplicated hard caregiver pairs from guests.csv AND relationships.json."""
    guest_map = event.guest_map
    pairs: set[tuple[str, str]] = set()

    for g in event.guests:
        if g.caregiver_id and g.caregiver_id != g.guest_id:
            if g.is_confirmed:
                a, b = sorted((g.guest_id, g.caregiver_id))
                pairs.add((a, b))

    for rel in event.relationships:
        if rel.type == "caregiver" and rel.mandatory and rel.a != rel.b:
            ga = guest_map.get(rel.a)
            gb = guest_map.get(rel.b)
            if (ga and ga.is_confirmed) or (gb and gb.is_confirmed):
                a, b = sorted((rel.a, rel.b))
                pairs.add((a, b))

    return sorted(pairs)


def extract_conflict_pairs(event: EventInput) -> list[tuple[str, str]]:
    """Hard conflict pairs between confirmed guests."""
    confirmed_ids = {g.guest_id for g in event.confirmed_guests}
    pairs: set[tuple[str, str]] = set()
    for rel in event.relationships:
        if rel.type == "conflict" and rel.a in confirmed_ids and rel.b in confirmed_ids:
            if rel.a != rel.b:
                pairs.add(tuple(sorted((rel.a, rel.b))))
    return sorted(pairs)


def extract_friend_pairs(event: EventInput) -> list[tuple[str, str, int]]:
    """Weighted friend pairs between confirmed guests."""
    confirmed_ids = {g.guest_id for g in event.confirmed_guests}
    weights: dict[tuple[str, str], int] = {}
    for rel in event.relationships:
        if rel.type == "friends" and rel.a in confirmed_ids and rel.b in confirmed_ids:
            if rel.a != rel.b and rel.weight > 0:
                key = tuple(sorted((rel.a, rel.b)))
                weights[key] = weights.get(key, 0) + rel.weight
    return [(a, b, w) for (a, b), w in sorted(weights.items())]


def move_cost_for_guest(guest: Guest) -> int:
    """Return numeric move cost for movable guests; locked guests are hard-pinned."""
    return MOVE_COSTS.get(guest.arrival_state, 1)
