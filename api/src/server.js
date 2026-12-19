'use strict';

const fs = require('fs');
const path = require('path');
const { createApp } = require('./app');
const { createStoreFromEnv } = require('./store');
const { createSolverRunnerFromEnv } = require('./solverRunner');
const { validateEventInput } = require('./validation');

const PORT = Number(process.env.PORT || 3001);

async function seedDemoEvent(store) {
  const fixtureDir = path.resolve(__dirname, '..', '..', 'data', 'fixtures', 'winter_wedding_400');
  if (!fs.existsSync(fixtureDir)) return;
  const guestsCsv = fs.readFileSync(path.join(fixtureDir, 'guests.csv'), 'utf-8');
  const venue = JSON.parse(fs.readFileSync(path.join(fixtureDir, 'venue.json'), 'utf-8'));
  const relationships = JSON.parse(
    fs.readFileSync(path.join(fixtureDir, 'relationships.json'), 'utf-8')
  );
  const validated = validateEventInput({ guests_csv: guestsCsv, venue, relationships });
  await store.putInput('demo-winter', validated);
  // eslint-disable-next-line no-console
  console.log(
    `Seeded event "demo-winter" (${validated.confirmed_count} confirmed guests, ${venue.tables.length} tables, venue_id=${venue.venue_id})`
  );
}

async function start() {
  const store = createStoreFromEnv();
  const solverRunner = createSolverRunnerFromEnv(store);
  if (process.env.SEED_DEMO !== 'false' && !process.env.EVENTS_TABLE) {
    await seedDemoEvent(store);
  }
  const app = createApp({ store, solverRunner });
  app.listen(PORT, () => {
    // eslint-disable-next-line no-console
    console.log(`ShaadiSync API listening on http://localhost:${PORT}`);
  });
}

start();
