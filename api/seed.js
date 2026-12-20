'use strict';

// Usage: node api/seed.js <API_BASE_URL> [event_id]
// Seeds the canonical 400-guest winter wedding dataset from datasets/ into the deployed API.
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const baseUrl = (process.argv[2] || process.env.API_BASE_URL || '').replace(/\/$/, '');
const eventId = process.argv[3] || process.env.EVENT_ID || 'demo-winter';

if (!baseUrl) {
  console.error('Usage: node api/seed.js <API_BASE_URL> [event_id]');
  process.exit(1);
}

async function run() {
  const healthRes = await fetch(`${baseUrl}/health`, { signal: AbortSignal.timeout(10000) });
  if (!healthRes.ok) {
    throw new Error(`Health check failed: HTTP ${healthRes.status}`);
  }

  const dataDir = join(__dirname, '..', 'datasets');
  const payload = {
    guests_csv: readFileSync(join(dataDir, 'guests.csv'), 'utf8').trimEnd(),
    venue: JSON.parse(readFileSync(join(dataDir, 'venue.json'), 'utf8')),
    relationships: JSON.parse(readFileSync(join(dataDir, 'relationships.json'), 'utf8')),
  };

  const res = await fetch(`${baseUrl}/events/${encodeURIComponent(eventId)}/input`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(15000),
  });
  const body = await res.json();
  if (!res.ok) {
    throw new Error(`Seed PUT failed (HTTP ${res.status}): ${body.error || JSON.stringify(body)}`);
  }

  console.log(
    `Seeded "${eventId}" at ${baseUrl}: input_version=${body.input_version}, ` +
      `venue_id=${body.venue_id}, confirmed=${body.confirmed_count}/${body.guest_count}`
  );
}

run().catch((err) => {
  console.error(err.message);
  process.exit(1);
});
