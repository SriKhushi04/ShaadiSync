"""Strict Pydantic v2 data models and parsers for the ShaadiSync solver core.

Intentionally contains ZERO OR-Tools imports so diagnostics and independent
validation remain completely decoupled from the CP-SAT solver.

Approved contract addition:
- `Table.draught_exposed: bool` (required) represents explicit draught exposure.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Zone = Literal["warm", "normal", "cold"]
RsvpStatus = Literal["confirmed", "cancelled", "pending"]
ArrivalState = Literal["not_arrived", "checked_in", "seated", "locked"]
RelationshipType = Literal["conflict", "caregiver", "friends"]
SolverStatus = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"]
SolverMode = Literal["optimize", "repair"]

MOVE_COSTS: dict[str, int] = {
    "not_arrived": 1,
    "checked_in": 5,
    "seated": 10,
}

REQUIRED_GUEST_COLUMNS = frozenset(
    {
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
)


def parse_bool_strict(value: str | bool | None, field_name: str, row_id: str) -> bool:
    """Strictly parse boolean CSV tokens without silently coercing malformed strings."""
    if isinstance(value, bool):
        return value
    if value is None:
        raise ValueError(f"Guest {row_id}: field '{field_name}' is missing")
    text = str(value).strip().lower()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    raise ValueError(f"Guest {row_id}: invalid boolean value {value!r} for '{field_name}'")


class Guest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    guest_id: str = Field(min_length=1)
    family_id: str = Field(min_length=1)
    rsvp: RsvpStatus
    warmth_required: bool
    avoid_draught: bool
    wheelchair_required: bool
    caregiver_id: str | None = None
    locked_table: str | None = None
    arrival_state: ArrivalState

    @field_validator("guest_id", "family_id", mode="before")
    @classmethod
    def _strip_required_str(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip()
        return v

    @field_validator("caregiver_id", "locked_table", mode="before")
    @classmethod
    def _empty_to_none(cls, v: object) -> object:
        if v is None:
            return None
        if isinstance(v, str):
            stripped = v.strip()
            return stripped if stripped else None
        return v

    @property
    def is_confirmed(self) -> bool:
        return self.rsvp == "confirmed"


class Heater(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    heater_id: str = Field(min_length=1)
    working: bool

    @field_validator("heater_id", mode="before")
    @classmethod
    def _strip_id(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v


class Table(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    table_id: str = Field(min_length=1)
    x: float
    y: float
    zone: Zone
    capacity: int = Field(ge=0)
    wheelchair_slots: int = Field(ge=0)
    route_verified: bool
    draught_exposed: bool
    heater_id: str | None = None
    active: bool
    approved: bool

    @field_validator("table_id", mode="before")
    @classmethod
    def _strip_id(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @field_validator("x", "y", mode="before")
    @classmethod
    def _int_coords_to_float(cls, v: object) -> object:
        # JSON integers like 90 are valid coordinates for float fields under strict mode
        if isinstance(v, int) and not isinstance(v, bool):
            return float(v)
        return v

    @field_validator("heater_id", mode="before")
    @classmethod
    def _empty_heater_to_none(cls, v: object) -> object:
        if v is None:
            return None
        if isinstance(v, str):
            stripped = v.strip()
            return stripped if stripped else None
        return v

    @model_validator(mode="after")
    def _check_slots_within_capacity(self) -> "Table":
        if self.wheelchair_slots > self.capacity:
            raise ValueError(
                f"Table {self.table_id}: wheelchair_slots ({self.wheelchair_slots}) "
                f"cannot exceed capacity ({self.capacity})"
            )
        return self


class Venue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    venue_id: str = Field(min_length=1)
    heaters: list[Heater]
    tables: list[Table]

    @field_validator("venue_id", mode="before")
    @classmethod
    def _strip_venue_id(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _check_unique_ids_and_heater_refs(self) -> "Venue":
        heater_ids: set[str] = set()
        for h in self.heaters:
            if h.heater_id in heater_ids:
                raise ValueError(f"Duplicate heater_id in venue {self.venue_id}: {h.heater_id}")
            heater_ids.add(h.heater_id)

        table_ids: set[str] = set()
        for t in self.tables:
            if t.table_id in table_ids:
                raise ValueError(f"Duplicate table_id in venue {self.venue_id}: {t.table_id}")
            table_ids.add(t.table_id)
            if t.heater_id is not None and t.heater_id not in heater_ids:
                raise ValueError(
                    f"Table {t.table_id} references unknown heater_id '{t.heater_id}' "
                    f"in venue {self.venue_id}"
                )
        return self

    def heater_map(self) -> dict[str, Heater]:
        return {h.heater_id: h for h in self.heaters}

    def table_map(self) -> dict[str, Table]:
        return {t.table_id: t for t in self.tables}

    def heater_working(self, table: Table) -> bool:
        if table.heater_id is None:
            return False
        heater = self.heater_map().get(table.heater_id)
        return bool(heater and heater.working)

    def is_table_usable(self, table: Table) -> bool:
        return table.active and table.approved and table.capacity > 0

    def is_table_warm_working(self, table: Table) -> bool:
        return self.is_table_usable(table) and table.zone == "warm" and self.heater_working(table)

    def verified_wheelchair_slots(self, table: Table) -> int:
        if not self.is_table_usable(table) or not table.route_verified:
            return 0
        return table.wheelchair_slots

    def is_table_draughty(self, table: Table) -> bool:
        """Approved rule: draught_exposed == True OR assigned heater working == False."""
        if table.draught_exposed:
            return True
        if table.heater_id is not None:
            heater = self.heater_map().get(table.heater_id)
            if heater is not None and not heater.working:
                return True
        return False


class Relationship(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    a: str = Field(min_length=1)
    b: str = Field(min_length=1)
    type: RelationshipType
    mandatory: bool
    weight: int = Field(ge=0)

    @field_validator("a", "b", mode="before")
    @classmethod
    def _strip_endpoint(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _no_self_loop(self) -> "Relationship":
        if self.a == self.b:
            raise ValueError(f"Relationship ({self.a}, {self.b}) cannot reference the same guest twice")
        return self


class EventInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    guests: list[Guest]
    venue: Venue
    relationships: list[Relationship] = Field(default_factory=list)
    input_version: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def _check_cross_references(self) -> "EventInput":
        guest_ids: set[str] = set()
        for g in self.guests:
            if g.guest_id in guest_ids:
                raise ValueError(f"Duplicate guest_id: {g.guest_id}")
            guest_ids.add(g.guest_id)

        table_ids = {t.table_id for t in self.venue.tables}

        for g in self.guests:
            if g.caregiver_id is not None:
                if g.caregiver_id == g.guest_id:
                    raise ValueError(f"Guest {g.guest_id} cannot list themselves as caregiver_id")
                if g.caregiver_id not in guest_ids:
                    raise ValueError(
                        f"Guest {g.guest_id} references unknown caregiver_id '{g.caregiver_id}'"
                    )
            if g.locked_table is not None and g.locked_table not in table_ids:
                raise ValueError(
                    f"Guest {g.guest_id} references unknown locked_table '{g.locked_table}'"
                )

        for rel in self.relationships:
            if rel.a not in guest_ids:
                raise ValueError(
                    f"Relationship ({rel.a}, {rel.b}, {rel.type}) references unknown guest '{rel.a}'"
                )
            if rel.b not in guest_ids:
                raise ValueError(
                    f"Relationship ({rel.a}, {rel.b}, {rel.type}) references unknown guest '{rel.b}'"
                )
        return self

    @property
    def confirmed_guests(self) -> list[Guest]:
        return [g for g in self.guests if g.is_confirmed]

    def guest_map(self) -> dict[str, Guest]:
        return {g.guest_id: g for g in self.guests}


class ShortageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    required: int
    available: int
    short_by: int
    necessary: bool = True
    message: str


class SolverResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignments: dict[str, str]
    solver_status: SolverStatus
    metrics: dict
    input_version: int = Field(ge=1)
    plan_version: int = Field(ge=1)
    validated: bool
    shortages: list[ShortageItem] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)


def extract_caregiver_pairs(event: EventInput) -> list[tuple[str, str]]:
    """Deduplicated mandatory caregiver pairs from guests.csv AND relationships.json."""
    gmap = event.guest_map()
    pairs: set[tuple[str, str]] = set()

    for g in event.guests:
        if g.caregiver_id is not None and g.is_confirmed:
            pairs.add(tuple(sorted((g.guest_id, g.caregiver_id))))

    for rel in event.relationships:
        if rel.type == "caregiver" and rel.mandatory:
            if gmap[rel.a].is_confirmed or gmap[rel.b].is_confirmed:
                pairs.add(tuple(sorted((rel.a, rel.b))))

    return sorted(pairs)


def extract_conflict_pairs(event: EventInput) -> list[tuple[str, str]]:
    """Hard conflict pairs between confirmed guests."""
    confirmed_ids = {g.guest_id for g in event.confirmed_guests}
    pairs: set[tuple[str, str]] = set()
    for rel in event.relationships:
        if rel.type == "conflict" and rel.a in confirmed_ids and rel.b in confirmed_ids:
            pairs.add(tuple(sorted((rel.a, rel.b))))
    return sorted(pairs)


def extract_friend_pairs(event: EventInput) -> list[tuple[str, str, int]]:
    """Weighted friend pairs between confirmed guests."""
    confirmed_ids = {g.guest_id for g in event.confirmed_guests}
    weights: dict[tuple[str, str], int] = {}
    for rel in event.relationships:
        if rel.type == "friends" and rel.a in confirmed_ids and rel.b in confirmed_ids and rel.weight > 0:
            key = tuple(sorted((rel.a, rel.b)))
            weights[key] = weights.get(key, 0) + rel.weight
    return [(a, b, w) for (a, b), w in sorted(weights.items())]


def parse_guests_csv(csv_text: str) -> list[Guest]:
    """Strictly parse guests.csv text into validated Guest models."""
    try:
        return _read_guests_csv(csv_text)
    except csv.Error as exc:
        raise ValueError(f"Invalid guests.csv: {exc}") from exc


def _read_guests_csv(csv_text: str) -> list[Guest]:
    stripped = csv_text.removeprefix("\ufeff").strip()
    if not stripped:
        raise ValueError("guests.csv is empty")

    reader = csv.DictReader(io.StringIO(stripped, newline=""), strict=True)
    if not reader.fieldnames:
        raise ValueError("guests.csv is missing a header row")

    reader.fieldnames = [name.strip() for name in reader.fieldnames]
    header_set = set(reader.fieldnames)
    if len(header_set) != len(reader.fieldnames):
        raise ValueError("guests.csv contains duplicate columns")
    missing = REQUIRED_GUEST_COLUMNS - header_set
    if missing:
        raise ValueError(f"guests.csv missing required columns: {sorted(missing)}")
    extra = header_set - REQUIRED_GUEST_COLUMNS
    if extra:
        raise ValueError(f"guests.csv contains unexpected columns: {sorted(extra)}")

    guests: list[Guest] = []
    for row_num, row in enumerate(reader, start=2):
        # Reject ragged rows where values overflow or underflow headers
        if None in row:
            raise ValueError(f"guests.csv row {row_num} has extra columns")
        if None in row.values():
            raise ValueError(f"guests.csv row {row_num} has missing columns")
        raw_gid = row.get("guest_id")
        if raw_gid is None or not raw_gid.strip():
            raise ValueError(f"guests.csv row {row_num} is missing guest_id")
        gid = raw_gid.strip()
        try:
            guests.append(
                Guest(
                    guest_id=gid,
                    family_id=(row.get("family_id") or "").strip(),
                    rsvp=(row.get("rsvp") or "").strip().lower(),
                    warmth_required=parse_bool_strict(row.get("warmth_required"), "warmth_required", gid),
                    avoid_draught=parse_bool_strict(row.get("avoid_draught"), "avoid_draught", gid),
                    wheelchair_required=parse_bool_strict(
                        row.get("wheelchair_required"), "wheelchair_required", gid
                    ),
                    caregiver_id=row.get("caregiver_id"),
                    locked_table=row.get("locked_table"),
                    arrival_state=(row.get("arrival_state") or "").strip().lower(),
                )
            )
        except ValidationError as exc:
            raise ValueError(f"guests.csv row {row_num} (guest {gid}) invalid: {exc}") from exc
    return guests


def move_cost_for_guest(guest: Guest) -> int:
    """Return weighted move cost for movable guests; locked guests are hard-pinned."""
    return MOVE_COSTS.get(guest.arrival_state, 1)


def resolve_effective_locks(
    event: EventInput,
    mode: SolverMode = "optimize",
    previous_assignments: dict[str, str] | None = None,
) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Resolve hard-pinned table assignments for confirmed guests.

    Returns:
        (effective_locks, lock_conflicts)
        where lock_conflicts holds (guest_id, locked_table, previous_table)
        when a guest has both `locked_table` and `arrival_state='locked'`
        pointing to different tables during repair.
    """
    locks: dict[str, str] = {}
    conflicts: list[tuple[str, str, str]] = []
    prev = previous_assignments or {}

    for g in event.confirmed_guests:
        prev_tid = prev.get(g.guest_id) if mode == "repair" else None
        if g.locked_table is not None:
            locks[g.guest_id] = g.locked_table
            if mode == "repair" and g.arrival_state == "locked" and prev_tid and prev_tid != g.locked_table:
                conflicts.append((g.guest_id, g.locked_table, prev_tid))
        elif mode == "repair" and g.arrival_state == "locked" and prev_tid:
            locks[g.guest_id] = prev_tid

    return locks, conflicts


def load_event_from_payload(payload: dict) -> tuple[EventInput, dict[str, str] | None]:
    """Parse and strictly validate a JSON solver payload (API/Lambda/CLI shape).

    Accepts:
        {
            "guests_csv": str,
            "venue": dict,
            "relationships": list[dict] (optional),
            "input_version": int (optional, default 1),
            "previous_assignments": dict[str, str] | None (optional),
        }

    Returns:
        (EventInput, previous_assignments)
    """
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object")
    if "guests_csv" not in payload or not isinstance(payload["guests_csv"], str):
        raise ValueError("Payload missing required string field 'guests_csv'")
    if "venue" not in payload or not isinstance(payload["venue"], dict):
        raise ValueError("Payload missing required object field 'venue'")

    guests = parse_guests_csv(payload["guests_csv"])
    venue = Venue.model_validate(payload["venue"])
    raw_rels = payload.get("relationships", [])
    if raw_rels is None:
        raw_rels = []
    if not isinstance(raw_rels, list):
        raise ValueError("Payload field 'relationships' must be a JSON array")
    relationships = [Relationship.model_validate(item) for item in raw_rels]

    raw_iv = payload.get("input_version", 1)
    if isinstance(raw_iv, bool) or not isinstance(raw_iv, int) or raw_iv < 1:
        raise ValueError(f"Payload field 'input_version' must be a positive integer, got {raw_iv!r}")

    raw_prev = payload.get("previous_assignments")
    previous_assignments: dict[str, str] | None = None
    if raw_prev is not None:
        if not isinstance(raw_prev, dict):
            raise ValueError("Payload field 'previous_assignments' must be an object or null")
        previous_assignments = {}
        for k, v in raw_prev.items():
            if not isinstance(k, str) or not isinstance(v, str) or not k.strip() or not v.strip():
                raise ValueError(
                    f"previous_assignments entries must be non-empty strings, got {k!r}: {v!r}"
                )
            previous_assignments[k.strip()] = v.strip()

    event = EventInput(
        guests=guests,
        venue=venue,
        relationships=relationships,
        input_version=raw_iv,
    )
    return event, previous_assignments


def load_event_from_dir(data_dir: Path, input_version: int = 1) -> EventInput:
    """Load and strictly validate guests.csv, venue.json, and relationships.json."""
    guests = parse_guests_csv((data_dir / "guests.csv").read_text(encoding="utf-8"))
    venue = Venue.model_validate(json.loads((data_dir / "venue.json").read_text(encoding="utf-8")))
    raw_rels = json.loads((data_dir / "relationships.json").read_text(encoding="utf-8"))
    if not isinstance(raw_rels, list):
        raise ValueError("relationships.json must be a JSON array")
    relationships = [Relationship.model_validate(item) for item in raw_rels]
    return EventInput(
        guests=guests,
        venue=venue,
        relationships=relationships,
        input_version=input_version,
    )
