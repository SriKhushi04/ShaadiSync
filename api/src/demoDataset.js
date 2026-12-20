'use strict';

const fs = require('fs');
const path = require('path');
const { validateEventInput } = require('./validation');

function resolveDemoDir() {
  const bundled = path.resolve(__dirname, '..', 'demo-data');
  if (fs.existsSync(path.join(bundled, 'guests.csv'))) {
    return bundled;
  }
  return path.resolve(__dirname, '..', '..', 'datasets');
}

function loadDemoInput() {
  const dir = resolveDemoDir();
  const guestsCsv = fs.readFileSync(path.join(dir, 'guests.csv'), 'utf-8');
  const venue = JSON.parse(fs.readFileSync(path.join(dir, 'venue.json'), 'utf-8'));
  const relationships = JSON.parse(
    fs.readFileSync(path.join(dir, 'relationships.json'), 'utf-8')
  );
  return validateEventInput({ guests_csv: guestsCsv, venue, relationships });
}

module.exports = { loadDemoInput, resolveDemoDir };
