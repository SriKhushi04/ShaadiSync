'use strict';

const REQUIRED_GUEST_COLS = [
  'guest_id',
  'family_id',
  'rsvp',
  'warmth_required',
  'avoid_draught',
  'wheelchair_required',
  'caregiver_id',
  'locked_table',
  'arrival_state',
];

const VALID_ZONES = new Set(['warm', 'normal', 'cold']);
const VALID_REL_TYPES = new Set(['conflict', 'caregiver', 'friends']);

function parseCsvRows(csvText) {
  const lines = String(csvText || '')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);

  if (lines.length === 0) {
    throw new Error('guests_csv is empty or missing header row');
  }
  const headers = lines[0].split(',').map((h) => h.trim());
  const missing = REQUIRED_GUEST_COLS.filter((c) => !headers.includes(c));
  if (missing.length > 0) {
    throw new Error(`guests_csv missing required columns: ${missing.join(', ')}`);
  }

  const rsvpIdx = headers.indexOf('rsvp');
  const idIdx = headers.indexOf('guest_id');
  let guestCount = 0;
  let confirmedCount = 0;
  for (let i = 1; i < lines.length; i += 1) {
    const cols = lines[i].split(',').map((v) => v.trim());
    if (!cols[idIdx]) continue;
    guestCount += 1;
    if ((cols[rsvpIdx] || '').toLowerCase() === 'confirmed') {
      confirmedCount += 1;
    }
  }
  return { guestCount, confirmedCount };
}

function validateVenue(venue) {
  if (!venue || typeof venue !== 'object') {
    throw new Error('venue must be an object');
  }
  if (!venue.venue_id || typeof venue.venue_id !== 'string' || !venue.venue_id.trim()) {
    throw new Error('venue.venue_id is required');
  }
  if (!Array.isArray(venue.heaters)) {
    throw new Error('venue.heaters must be an array');
  }
  if (!Array.isArray(venue.tables)) {
    throw new Error('venue.tables must be an array');
  }
  for (const h of venue.heaters) {
    if (!h.heater_id) throw new Error('Each heater requires heater_id');
    if (typeof h.working !== 'boolean') throw new Error(`Heater ${h.heater_id} requires boolean working`);
  }
  for (const t of venue.tables) {
    if (!t.table_id) throw new Error('Each table requires table_id');
    if (!VALID_ZONES.has(String(t.zone || '').toLowerCase())) {
      throw new Error(`Table ${t.table_id} has invalid zone: ${t.zone}`);
    }
    if (typeof t.capacity !== 'number' || t.capacity < 0) {
      throw new Error(`Table ${t.table_id} requires non-negative numeric capacity`);
    }
    if (typeof t.wheelchair_slots !== 'number' || t.wheelchair_slots < 0) {
      throw new Error(`Table ${t.table_id} requires non-negative numeric wheelchair_slots`);
    }
  }
}

function validateRelationships(relationships) {
  if (!Array.isArray(relationships)) {
    throw new Error('relationships must be an array');
  }
  for (const rel of relationships) {
    if (!rel.a || !rel.b) {
      throw new Error('Each relationship requires a and b');
    }
    if (!VALID_REL_TYPES.has(String(rel.type || '').toLowerCase())) {
      throw new Error(`Invalid relationship type: ${rel.type}`);
    }
  }
}

function validateEventInput(body) {
  if (!body || typeof body !== 'object') {
    throw new Error('Request body must be a JSON object');
  }
  if (typeof body.guests_csv !== 'string') {
    throw new Error('guests_csv string is required');
  }
  const counts = parseCsvRows(body.guests_csv);
  validateVenue(body.venue);
  const relationships = body.relationships === undefined ? [] : body.relationships;
  validateRelationships(relationships);

  return {
    guests_csv: body.guests_csv,
    venue: body.venue,
    relationships,
    guest_count: counts.guestCount,
    confirmed_count: counts.confirmedCount,
  };
}

module.exports = {
  REQUIRED_GUEST_COLS,
  validateEventInput,
};
