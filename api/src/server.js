'use strict';

const fs = require('fs');
const path = require('path');
const { validateEventInput } = require('./validation');

const PORT = Number(process.env.PORT || 3001);

async function seedDemoEvent(store) {
  const fixtureDir = path.resolve(__dirname, '..', '..', 'datasets');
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
  const { createApp } = require('./app');
  const { createStoreFromEnv } = require('./store');
  const { createSolverRunnerFromEnv } = require('./solverRunner');
  const store = createStoreFromEnv();
  const solverRunner = createSolverRunnerFromEnv(store);
  if (process.env.SEED_DEMO !== 'false' && !process.env.EVENTS_TABLE) {
    await seedDemoEvent(store);
  }
  const app = createApp({ store, solverRunner });
  if (process.argv.includes('--preview')) {
    const express = require('express');
    const preview = express();
    preview.use('/api', app);
    preview.use(express.static(path.resolve(__dirname, '../../frontend/dist')));
    const server = preview.listen(0, '127.0.0.1', () => {
      const url = `http://127.0.0.1:${server.address().port}/`;
      console.log(`ShaadiSync preview: ${url} (press Ctrl+C to stop)`);
      if (process.platform === 'win32') {
        require('node:child_process').execFile('rundll32.exe', ['url.dll,FileProtocolHandler', url]);
      }
    });
    return;
  }
  app.listen(PORT, () => {
    // eslint-disable-next-line no-console
    console.log(`ShaadiSync API listening on http://localhost:${PORT}`);
  });
}

if (require.main === module) {
  start().catch((error) => {
    console.error('API startup failed:', error.message);
    process.exitCode = 1;
  });
}

module.exports = { seedDemoEvent };
