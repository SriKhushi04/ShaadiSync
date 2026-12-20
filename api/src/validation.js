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

function parseGuests(csvText) {
  const text = csvText.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim();
  // Match one complete CSV field at the cursor, including escaped quotes and embedded newlines.
  const field = /(?:"((?:[^"]|"")*)"|([^",\n]*))(,|\n|$)/y;
  const guests = [];
  let dataStart;
  const ids = new Set();
  let headers;
  let row = [];
  let offset = 0;
  while (offset <= text.length) {
    const number = guests.length + 2;
    field.lastIndex = offset;
    const match = field.exec(text);
    if (!match) throw new Error('Invalid CSV quoting near record ' + (headers ? number : 1));
    offset = field.lastIndex;
    row.push((match[1]?.replace(/""/g, '"') ?? match[2]).trim());
    if (row.length > REQUIRED_GUEST_COLS.length) throw new Error('Too many CSV columns');
    if (match[3] === ',') continue;
    if (row.length === 1 && match[0] === '\n') {
      row = [];
      continue;
    }
    if (!headers) {
      headers = row;
      dataStart = offset;
      if (!REQUIRED_GUEST_COLS.every((name) => headers.includes(name))) {
        throw new Error('Expected CSV columns: ' + REQUIRED_GUEST_COLS.join(', '));
      }
    } else {
      if (row.length !== headers.length) throw new Error('Missing CSV columns at record ' + number);
      const guest = Object.fromEntries(headers.map((name, i) => [name, row[i]]));
      const id = uniqueId(guest, 'guest_id', ids);
      if (!guest.family_id) throw new Error(id + ': missing family_id');
      guest.rsvp = guest.rsvp.toLowerCase();
      guest.arrival_state = guest.arrival_state.toLowerCase();
      if (!['confirmed', 'cancelled', 'pending'].includes(guest.rsvp)) throw new Error(id + ': invalid rsvp');
      if (!['not_arrived', 'checked_in', 'seated', 'locked'].includes(guest.arrival_state)) {
        throw new Error(id + ': invalid arrival_state');
      }
      for (const key of ['warmth_required', 'avoid_draught', 'wheelchair_required']) {
        const value = guest[key].toLowerCase();
        if (['yes', 'true', '1'].includes(value)) guest[key] = true;
        else if (['no', 'false', '0'].includes(value)) guest[key] = false;
        else throw new Error(id + ': invalid ' + key);
      }
      guests.push(guest);
    }
    if (!match[3]) break;
    row = [];
  }
  if (!headers) throw new Error('Missing guest CSV header');
  return { guests, csv: headers.join(',') + '\n' + text.slice(dataStart) };
}

function rejectUnknownFields(item, allowed, label) {
  for (const field of Object.keys(item)) {
    if (!allowed.includes(field)) throw new Error(`${label}: unexpected field ${field}`);
  }
}

function uniqueId(item, field, seen) {
  const value = item?.[field];
  if (typeof value !== 'string' || !value.trim()) throw new Error(`${field} is required`);
  const id = value.trim();
  if (seen.has(id)) throw new Error(`Duplicate ${field}: ${id}`);
  seen.add(id);
  return id;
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
  rejectUnknownFields(venue, ['venue_id', 'tables', 'heaters'], 'Venue');
  const heaters = new Set();
  const tables = new Set();
  for (const h of venue.heaters) {
    uniqueId(h, 'heater_id', heaters);
    rejectUnknownFields(h, ['heater_id', 'working'], 'Heater');
    if (typeof h.working !== 'boolean') throw new Error(`Heater ${h.heater_id} requires boolean working`);
  }
  for (const t of venue.tables) {
    const id = uniqueId(t, 'table_id', tables);
    rejectUnknownFields(t, [
      'table_id', 'x', 'y', 'zone', 'capacity', 'wheelchair_slots', 'route_verified',
      'draught_exposed', 'heater_id', 'active', 'approved',
    ], `Table ${id}`);
    if (!VALID_ZONES.has(t.zone)) {
      throw new Error(`Table ${t.table_id} has invalid zone: ${t.zone}`);
    }
    if (!Number.isFinite(t.x) || !Number.isFinite(t.y)) {
      throw new Error(`Table ${id} requires numeric x and y coordinates`);
    }
    for (const field of ['capacity', 'wheelchair_slots']) {
      if (!Number.isSafeInteger(t[field]) || t[field] < 0) {
        throw new Error(`Table ${id} requires a non-negative integer for ${field}`);
      }
    }
    if (t.wheelchair_slots > t.capacity) {
      throw new Error(`Table ${id}: wheelchair_slots cannot exceed capacity`);
    }
    for (const field of ['active', 'approved', 'route_verified', 'draught_exposed']) {
      if (typeof t[field] !== 'boolean') throw new Error(`Table ${id} requires boolean ${field}`);
    }
    if (t.heater_id != null) {
      if (typeof t.heater_id !== 'string') throw new Error(`Table ${id} has invalid heater_id`);
      const heater = t.heater_id.trim();
      if (heater && !heaters.has(heater)) throw new Error(`Table ${id}: unknown heater_id ${heater}`);
    }
  }
  return {
    venue_id: venue.venue_id.trim(),
    heaters: venue.heaters.map((h) => ({ ...h, heater_id: h.heater_id.trim() })),
    tables: venue.tables.map((t) => ({
      ...t, table_id: t.table_id.trim(), heater_id: t.heater_id?.trim() || null,
    })),
  };
}

function validateRelationships(relationships, ids) {
  if (!Array.isArray(relationships)) throw new Error('relationships must be an array');
  return relationships.map((rel, index) => {
    const label = 'Relationship ' + (index + 1);
    if (typeof rel?.a !== 'string' || typeof rel.b !== 'string') throw new Error(label + ': missing endpoints');
    rejectUnknownFields(rel, ['a', 'b', 'type', 'mandatory', 'weight'], label);
    const a = rel.a.trim();
    const b = rel.b.trim();
    if (a === b || !ids.has(a) || !ids.has(b)) throw new Error(label + ': invalid guest pair ' + a + ', ' + b);
    if (!VALID_REL_TYPES.has(rel.type)) throw new Error(label + ': invalid type');
    if (typeof rel.mandatory !== 'boolean') throw new Error(label + ': invalid mandatory flag');
    if (!Number.isSafeInteger(rel.weight) || rel.weight < 0) throw new Error(label + ': invalid weight');
    return { ...rel, a, b };
  });
}

function validateEventInput(body) {
  if (!body || typeof body !== 'object') {
    throw new Error('Request body must be a JSON object');
  }
  if (typeof body.guests_csv !== 'string') {
    throw new Error('guests_csv string is required');
  }
  const { guests, csv } = parseGuests(body.guests_csv);
  const venue = validateVenue(body.venue);
  const ids = new Set(guests.map((g) => g.guest_id));
  const tables = new Set(venue.tables.map((t) => t.table_id));
  for (const g of guests) {
    if (g.caregiver_id && (g.caregiver_id === g.guest_id || !ids.has(g.caregiver_id))) {
      throw new Error(g.guest_id + ': invalid caregiver_id');
    }
    if (g.locked_table && !tables.has(g.locked_table)) throw new Error(g.guest_id + ': unknown locked_table');
  }
  const relationships = validateRelationships(body.relationships === undefined ? [] : body.relationships, ids);
  return {
    guests_csv: csv,
    guests,
    venue,
    relationships,
    guest_count: guests.length,
    confirmed_count: guests.filter((g) => g.rsvp === 'confirmed').length,
  };
}

module.exports = {
  REQUIRED_GUEST_COLS,
  parseGuests,
  validateEventInput,
};
