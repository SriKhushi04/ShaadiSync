'use strict';

// Usage: node api/smoke.js [API base URL]. Each run uses a fresh synthetic event.
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { setTimeout: wait } = require('node:timers/promises');

const base = (process.argv[2] || 'http://127.0.0.1:3001').replace(/\/$/, '');
const event = '/events/smoke-' + randomUUID();

async function request(path, method = 'GET', body, status = 200) {
  const response = await fetch(base + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  });
  const data = await response.json();
  assert.equal(response.status, status, method + ' ' + path + ': ' + (data.error || response.status));
  return data;
}

async function solve(mode) {
  const job = await request(event + '/' + mode, 'POST', { seed: 42, time_limit_seconds: 20 }, 202);
  const deadline = Date.now() + 90000;
  while (Date.now() < deadline) {
    await wait(600);
    const result = await request('/jobs/' + job.job_id);
    if (['RUNNING', 'QUEUED'].includes(result.status)) continue;
    console.log(mode, result.status, result.solver_status, result.error || '');
    return result;
  }
  throw new Error('Job timed out: ' + job.job_id);
}

async function run() {
  console.log(base + event);
  const read = name => readFileSync(join(__dirname, '..', 'datasets', name), 'utf8');
  const input = {
    guests_csv: read('guests.csv').trimEnd(),
    venue: JSON.parse(read('venue.json')),
    relationships: JSON.parse(read('relationships.json')),
  };
  const save = version => request(event + '/input', 'PUT', { ...input, expected_input_version: version });
  const approve = (v, status) => request(event + '/plans/' + v + '/approve', 'POST', {}, status);
  const preview = await request(event + '/input/preview', 'POST', input);
  assert.equal(preview.confirmed_count, 400);
  await save(0);
  assert.equal((await solve('optimize')).validated, true);
  const original = await request(event + '/plans/latest');
  assert.equal(Object.keys(original.assignments).length, 400);
  await approve(original.plan_version, 200);
  input.guests_csv += '\nG9001,F901,confirmed,true,true,false,,,not_arrived\nG9002,F901,confirmed,false,false,false,,,not_arrived';
  await save(1);
  await approve(original.plan_version, 409);
  const repair = await solve('repair');
  assert.equal(repair.previous_plan_version, original.plan_version);
  assert.equal(repair.validated, true);
  const updated = await request(event + '/plans/' + repair.plan_version);
  assert.equal(Object.keys(updated.assignments).length, 402);
  assert.deepEqual(updated.metrics.newly_seated_guest_ids, ['G9001', 'G9002']);
  const moved = Object.keys(original.assignments).filter(id => original.assignments[id] !== updated.assignments[id]);
  assert.deepEqual(updated.metrics.moved_guest_ids.slice().sort(), moved.sort());
  await approve(repair.plan_version, 200);
  for (const table of input.venue.tables.slice(-3)) table.active = false;
  await save(2);
  const failed = await solve('repair');
  assert.equal(failed.solver_status, 'INFEASIBLE');
  assert.ok(failed.shortages.some(s => s.required === 402 && s.available === 390 && s.short_by === 12));
  for (const key of ['latest', 'approved']) {
    assert.equal((await request(event + '/plans/' + key)).plan_version, repair.plan_version);
  }
  console.log('Passed: approval, stale write, family repair, movement diff and shortage.');
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
