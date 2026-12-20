'use strict';

const http = require('http');
const { createApp } = require('../src/app');
const { MemoryStore } = require('../src/store/memory');
const { seedDemoEvent } = require('../src/server');
const { createLocalSubprocessRunner } = require('../src/solverRunner');

function makeRequest(server, method, urlPath, body) {
  return new Promise((resolve, reject) => {
    const addr = server.address();
    const payload = body ? JSON.stringify(body) : null;
    const req = http.request(
      {
        hostname: '127.0.0.1',
        port: addr.port,
        path: urlPath,
        method,
        headers: payload
          ? {
              'Content-Type': 'application/json',
              'Content-Length': Buffer.byteLength(payload),
            }
          : {},
      },
      (res) => {
        let data = '';
        res.on('data', (c) => {
          data += c;
        });
        res.on('end', () => {
          resolve({
            status: res.statusCode,
            json: data ? JSON.parse(data) : null,
          });
        });
      }
    );
    req.on('error', reject);
    if (payload) req.write(payload);
    req.end();
  });
}

const SAMPLE_INPUT = {
  guests_csv: [
    'guest_id,family_id,rsvp,warmth_required,avoid_draught,wheelchair_required,caregiver_id,locked_table,arrival_state',
    'G1,F1,confirmed,true,true,true,G2,,not_arrived',
    'G2,F1,confirmed,false,false,false,,,checked_in',
    'G3,F2,cancelled,false,false,false,,,not_arrived',
  ].join('\n'),
  venue: {
    venue_id: 'v-api-test',
    heaters: [{ heater_id: 'H1', working: true }],
    tables: [
      {
        table_id: 'T1',
        x: 10,
        y: 10,
        zone: 'warm',
        capacity: 4,
        wheelchair_slots: 2,
        route_verified: true,
        draught_exposed: false,
        heater_id: 'H1',
        active: true,
        approved: true,
      },
    ],
  },
  relationships: [],
};

describe('ShaadiSync API contract', () => {
  let server;
  let store;
  let dispatched;

  beforeEach(async () => {
    store = new MemoryStore();
    dispatched = [];
    const solverRunner = async (ctx) => {
      dispatched.push(ctx);
    };
    const app = createApp({ store, solverRunner });
    server = app.listen(0);
    await new Promise((r) => server.once('listening', r));
  });

  afterEach(async () => {
    await new Promise((r) => server.close(r));
  });

  test('PUT /events/:id/input validates and increments input_version', async () => {
    const bad = await makeRequest(server, 'PUT', '/events/e1/input', {
      guests_csv: 'guest_id\nG1',
      venue: SAMPLE_INPUT.venue,
    });
    expect(bad.status).toBe(400);

    const res1 = await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    expect(res1.status).toBe(200);
    expect(res1.json.input_version).toBe(1);
    expect(res1.json.guest_count).toBe(3);
    expect(res1.json.confirmed_count).toBe(2);

    const res2 = await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    expect(res2.status).toBe(200);
    expect(res2.json.input_version).toBe(2);
  });

  test('preview validates without creating or changing an event', async () => {
    const preview = body => makeRequest(server, 'POST', '/events/e1/input/preview', body);
    expect((await preview(SAMPLE_INPUT)).json.confirmed_count).toBe(2);
    expect(await store.getEvent('e1')).toBeNull();
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    for (const bad of [
      { guests_csv: SAMPLE_INPUT.guests_csv.replace('G2,F1', 'G1,F1') },
      { guests_csv: SAMPLE_INPUT.guests_csv.replace('G2,,', 'G9,,') },
      { guests_csv: SAMPLE_INPUT.guests_csv.replace('G2,,', 'G2,T99,') },
      { relationships: [{ a: 'G1', b: 'unknown', type: 'conflict', mandatory: true, weight: 1 }] },
    ]) {
      expect((await preview({ ...SAMPLE_INPUT, ...bad })).status).toBe(400);
    }
    expect((await store.getEvent('e1')).input_version).toBe(1);
  });

  test('missing Python fails the job without publishing a plan', async () => {
    await store.putInput('e1', SAMPLE_INPUT);
    const job = await store.createJob('e1', 'optimize', 1);
    const run = createLocalSubprocessRunner({ store, pythonBin: 'shaadisync-missing-python' });
    await run({ job, input: SAMPLE_INPUT, options: {} });
    for (let attempt = 0; attempt < 100 && job.status !== 'FAILED'; attempt++) {
      await new Promise((resolve) => setTimeout(resolve, 20));
    }
    expect(job.status).toBe('FAILED');
    expect(job.error).toMatch(/SOLVER_PYTHON/);
    expect(await store.getLatestPlan('e1')).toBeNull();
  });

  test('demo-winter uses the current 400-guest venue', async () => {
    await seedDemoEvent(store);
    const { json } = await makeRequest(server, 'GET', '/events/demo-winter/input');
    expect(json.confirmed_count).toBe(400);
    expect(json.venue.tables).toHaveLength(42);
    expect(json.venue.tables.every((t) => typeof t.draught_exposed === 'boolean')).toBe(true);
  });

  test.each([
    { draught_exposed: undefined },
    { wheelchair_slots: 5 },
    { heater_id: 'missing' },
    { extra: true },
  ])('a rejected venue edit preserves the saved revision: %j', async (patch) => {
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    const edit = structuredClone(SAMPLE_INPUT);
    Object.assign(edit.venue.tables[0], patch);
    const result = await makeRequest(server, 'PUT', '/events/e1/input', edit);
    expect(result.status).toBe(400);
    expect(result.json.error).toContain(Object.keys(patch)[0]);
    const current = await makeRequest(server, 'GET', '/events/e1/input');
    expect(current.json.input_version).toBe(1);
    expect(current.json.venue).toEqual(SAMPLE_INPUT.venue);
  });

  test('POST optimize returns 202 + job id and GET /jobs/:id tracks status', async () => {
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    const opt = await makeRequest(server, 'POST', '/events/e1/optimize', { seed: 7 });
    expect(opt.status).toBe(202);
    expect(opt.json.job_id).toBeTruthy();
    expect(opt.json.plan_version).toBe(1);
    expect(dispatched).toHaveLength(1);
    expect(dispatched[0].options.time_limit_seconds).toBeGreaterThanOrEqual(15);
    expect(dispatched[0].options.time_limit_seconds).toBeLessThanOrEqual(30);

    const jobRes = await makeRequest(server, 'GET', `/jobs/${opt.json.job_id}`);
    expect(jobRes.status).toBe(200);
    expect(jobRes.json.status).toBe('QUEUED');
  });

  test('refuses to publish unvalidated plans and blocks repair without baseline', async () => {
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    const noBase = await makeRequest(server, 'POST', '/events/e1/repair', {});
    expect(noBase.status).toBe(409);

    await expect(
      store.saveValidatedPlan('e1', {
        assignments: { G1: 'T1', G2: 'T1' },
        solver_status: 'FEASIBLE',
        metrics: {},
        input_version: 1,
        plan_version: 1,
        validated: false,
      })
    ).rejects.toThrow(/unvalidated/i);

    const latest = await makeRequest(server, 'GET', '/events/e1/plans/latest');
    expect(latest.status).toBe(404);
  });

  test('approve succeeds on current validated plan and returns 409 when stale', async () => {
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    await store.saveValidatedPlan('e1', {
      assignments: { G1: 'T1', G2: 'T1' },
      solver_status: 'OPTIMAL',
      metrics: { unmet_avoid_draught: 0 },
      input_version: 1,
      plan_version: 1,
      validated: true,
    });

    const latest = await makeRequest(server, 'GET', '/events/e1/plans/latest');
    expect(latest.status).toBe(200);
    expect(latest.json.validated).toBe(true);

    const ok = await makeRequest(server, 'POST', '/events/e1/plans/1/approve', {});
    expect(ok.status).toBe(200);
    expect(ok.json.approved).toBe(true);

    // Update input -> plan v1 is now stale
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    const staleInput = await makeRequest(server, 'POST', '/events/e1/plans/1/approve', {});
    expect(staleInput.status).toBe(409);
    expect(staleInput.json.error).toMatch(/stale/i);

    // Publish plan v2 for input v2, approve v2 succeeds, approving v1 still 409
    await store.saveValidatedPlan('e1', {
      assignments: { G1: 'T1', G2: 'T1' },
      solver_status: 'OPTIMAL',
      metrics: { unmet_avoid_draught: 0 },
      input_version: 2,
      plan_version: 2,
      validated: true,
    });
    const ok2 = await makeRequest(server, 'POST', '/events/e1/plans/2/approve', {});
    expect(ok2.status).toBe(200);
    const superseded = await makeRequest(server, 'POST', '/events/e1/plans/1/approve', {});
    expect(superseded.status).toBe(409);
  });

  test('repair defaults to the approved plan even after an edit and a newer draft', async () => {
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    const plan = { validated: true, solver_status: 'FEASIBLE', assignments: { G1: 'T1', G2: 'T1' } };
    for (const version of [1, 2]) {
      const job = await store.createJob('e1', 'optimize', version);
      await store.saveValidatedPlan('e1', { ...plan, input_version: version, plan_version: job.plan_version });
      if (version === 1) {
        expect((await store.approvePlan('e1', 1)).status).toBe(200);
        await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
      }
    }
    const repair = (body) => makeRequest(server, 'POST', '/events/e1/repair', body);
    expect((await repair({})).json.previous_plan_version).toBe(1);
    expect(dispatched[0].previousPlan.plan_version).toBe(1);
    expect((await repair({ previous_plan_version: 2 })).json.previous_plan_version).toBe(2);
    expect((await repair({ previous_plan_version: 0 })).status).toBe(400);
    expect((await repair({ previous_plan_version: 99 })).status).toBe(409);
    expect((await repair({ expected_baseline_version: 2 })).status).toBe(409);
    expect(dispatched).toHaveLength(2);
  });

  test('only one concurrent edit of the same revision succeeds', async () => {
    const save = (version) => makeRequest(server, 'PUT', '/events/e1/input',
      { ...SAMPLE_INPUT, expected_input_version: version });
    expect((await save(0)).status).toBe(200);
    const edits = await Promise.all(Array.from({ length: 24 }, () => save(1)));
    expect(edits.filter((r) => r.status === 200)).toHaveLength(1);
    expect(edits.filter((r) => r.status === 409)).toHaveLength(23);
    expect((await store.getEvent('e1')).input_version).toBe(2);
    expect((await save(-1)).status).toBe(400);
    for (const mode of ['optimize', 'repair']) {
      const res = await makeRequest(server, 'POST', '/events/e1/' + mode, { expected_input_version: 1 });
      expect(res.status).toBe(409);
    }
    expect(dispatched).toHaveLength(0);
  });

  test('older results remain accessible without displacing the latest or approved plan', async () => {
    await store.putInput('e1', SAMPLE_INPUT);
    const finish = async (version) => {
      const job = jobs[version - 1];
      await store.saveValidatedPlan('e1', {
        validated: true, solver_status: 'FEASIBLE', input_version: 1, plan_version: version,
        assignments: { G1: 'T1', G2: 'T1' },
      });
      await store.updateJob(job.job_id, { status: 'COMPLETED', validated: true });
    };
    const jobs = await Promise.all([1, 2, 3, 4].map(() => store.createJob('e1', 'optimize', 1)));
    await finish(2);
    await store.approvePlan('e1', 2);
    await finish(3);
    await finish(1);
    await store.putInput('e1', SAMPLE_INPUT);
    await finish(4);
    for (const [path, version] of [['latest', 3], ['approved', 2], ['1', 1], ['4', 4]]) {
      const response = await makeRequest(server, 'GET', '/events/e1/plans/' + path);
      expect(response.json.plan_version).toBe(version);
    }
    for (const job of [jobs[0], jobs[3]]) {
      expect((await store.getJob(job.job_id)).status).toBe('SUPERSEDED');
      expect((await store.approvePlan('e1', job.plan_version)).status).toBe(409);
    }
  });

  test('repair dispatches with previous validated plan', async () => {
    await makeRequest(server, 'PUT', '/events/e1/input', SAMPLE_INPUT);
    await store.saveValidatedPlan('e1', {
      assignments: { G1: 'T1', G2: 'T1' },
      solver_status: 'OPTIMAL',
      metrics: {},
      input_version: 1,
      plan_version: 1,
      validated: true,
    });
    const rep = await makeRequest(server, 'POST', '/events/e1/repair', {});
    expect(rep.status).toBe(202);
    expect(rep.json.mode).toBe('repair');
    expect(rep.json.previous_plan_version).toBe(1);
    expect(dispatched[0].previousPlan.assignments).toEqual({ G1: 'T1', G2: 'T1' });
  });

  test('PUT /events/:id/input accepts relationships: null like the Python solver', async () => {
    const res = await makeRequest(server, 'PUT', '/events/e-null-rel/input', {
      ...SAMPLE_INPUT,
      relationships: null,
    });
    expect(res.status).toBe(200);
    expect(res.json.relationships).toEqual([]);
  });
});

describe('ShaadiSync API <-> Python solver end-to-end', () => {
  let server;
  let store;

  beforeEach(async () => {
    store = new MemoryStore();
    const solverRunner = createLocalSubprocessRunner({ store });
    server = createApp({ store, solverRunner }).listen(0);
    await new Promise((r) => server.once('listening', r));
  });

  afterEach(async () => {
    await new Promise((r) => server.close(r));
  });

  async function waitForJob(jobId, maxPolls = 150) {
    for (let i = 0; i < maxPolls; i++) {
      const res = await makeRequest(server, 'GET', `/jobs/${jobId}`);
      if (!['QUEUED', 'RUNNING'].includes(res.json.status)) return res.json;
      await new Promise((r) => setTimeout(r, 100));
    }
    throw new Error(`Timed out waiting for job ${jobId}`);
  }

  test('optimize -> approve -> late RSVP + cancellation repair -> infeasible repair keeps approved plan', async () => {
    const baseInput = {
      guests_csv: [
        'guest_id,family_id,rsvp,warmth_required,avoid_draught,wheelchair_required,caregiver_id,locked_table,arrival_state',
        'G1,F1,confirmed,true,true,true,G2,,locked',
        'G2,F1,confirmed,false,false,false,,,seated',
        'G3,F2,confirmed,false,false,false,,,checked_in',
      ].join('\n'),
      venue: {
        venue_id: 'v-e2e',
        heaters: [{ heater_id: 'H1', working: true }],
        tables: [
          {
            table_id: 'T1',
            x: 10,
            y: 10,
            zone: 'warm',
            capacity: 3,
            wheelchair_slots: 1,
            route_verified: true,
            draught_exposed: false,
            heater_id: 'H1',
            active: true,
            approved: true,
          },
        ],
      },
      relationships: [],
    };

    expect((await makeRequest(server, 'PUT', '/events/e2e/input', { ...baseInput, expected_input_version: 0 })).status).toBe(200);
    const optStart = await makeRequest(server, 'POST', '/events/e2e/optimize', { seed: 42, time_limit_seconds: 15 });
    expect(optStart.status).toBe(202);
    const optJob = await waitForJob(optStart.json.job_id);
    expect(optJob.status).toBe('COMPLETED');
    expect(optJob.validated).toBe(true);
    expect(optJob.solver_status).toBe('OPTIMAL');

    const v1 = await makeRequest(server, 'GET', '/events/e2e/plans/latest');
    expect(Object.keys(v1.json.assignments).sort()).toEqual(['G1', 'G2', 'G3']);
    expect((await makeRequest(server, 'POST', '/events/e2e/plans/1/approve', {})).status).toBe(200);

    // G3 cancels, late RSVP G4 confirms (fills freed seat; G1 & G2 stay pinned)
    const disruptedInput = {
      ...baseInput,
      expected_input_version: 1,
      guests_csv: [
        'guest_id,family_id,rsvp,warmth_required,avoid_draught,wheelchair_required,caregiver_id,locked_table,arrival_state',
        'G1,F1,confirmed,true,true,true,G2,,locked',
        'G2,F1,confirmed,false,false,false,,,seated',
        'G3,F2,cancelled,false,false,false,,,checked_in',
        'G4,F3,confirmed,false,false,false,,,not_arrived',
      ].join('\n'),
    };
    expect((await makeRequest(server, 'PUT', '/events/e2e/input', disruptedInput)).status).toBe(200);
    const repStart = await makeRequest(server, 'POST', '/events/e2e/repair', { seed: 42, time_limit_seconds: 15 });
    expect(repStart.status).toBe(202);
    const repJob = await waitForJob(repStart.json.job_id);
    expect(repJob.status).toBe('COMPLETED');
    expect(repJob.validated).toBe(true);

    const v2 = await makeRequest(server, 'GET', `/events/e2e/plans/${repJob.plan_version}`);
    expect(Object.keys(v2.json.assignments).sort()).toEqual(['G1', 'G2', 'G4']);
    expect(v2.json.previous_plan_version).toBe(1);
    expect(v2.json.metrics.moved_guests).toBe(0);
    expect(v2.json.metrics.newly_seated_guest_ids).toEqual(['G4']);
    expect((await makeRequest(server, 'POST', `/events/e2e/plans/${v2.json.plan_version}/approve`, {})).status).toBe(200);

    // Impossible repair (4 confirmed guests vs 3 seats) returns INFEASIBLE + shortages & keeps v2 approved
    const overbooked = {
      ...disruptedInput,
      expected_input_version: 2,
      guests_csv: disruptedInput.guests_csv + '\nG5,F4,confirmed,false,false,false,,,not_arrived',
    };
    expect((await makeRequest(server, 'PUT', '/events/e2e/input', overbooked)).status).toBe(200);
    const badStart = await makeRequest(server, 'POST', '/events/e2e/repair', { seed: 42, time_limit_seconds: 15 });
    const badJob = await waitForJob(badStart.json.job_id);
    expect(badJob.status).toBe('FAILED');
    expect(badJob.validated).toBe(false);
    expect(badJob.solver_status).toBe('INFEASIBLE');
    expect(badJob.shortages.some((s) => s.required === 4 && s.available === 3 && s.short_by === 1)).toBe(true);
    expect((await makeRequest(server, 'GET', '/events/e2e/plans/approved')).json.plan_version).toBe(v2.json.plan_version);
    expect((await makeRequest(server, 'GET', '/events/e2e/plans/latest')).json.plan_version).toBe(v2.json.plan_version);

    // Reset restores canonical 400 confirmed guests, 42 tables (10 warm, 22 normal, 10 cold), clears plans, and optimizes
    const reset1 = await makeRequest(server, 'POST', '/events/e2e/reset', {});
    expect(reset1.status).toBe(200);
    expect(reset1.json.confirmed_count).toBe(400);
    expect(reset1.json.venue.tables).toHaveLength(42);
    expect(reset1.json.venue.tables.filter((t) => t.zone === 'warm')).toHaveLength(10);
    expect(reset1.json.venue.tables.filter((t) => t.zone === 'normal')).toHaveLength(22);
    expect(reset1.json.venue.tables.filter((t) => t.zone === 'cold')).toHaveLength(10);
    expect(reset1.json.latest_plan_version).toBe(0);
    expect(reset1.json.approved_plan_version).toBeNull();
    expect((await makeRequest(server, 'GET', '/events/e2e/plans/latest')).status).toBe(404);
    expect((await makeRequest(server, 'GET', '/events/e2e/plans/approved')).status).toBe(404);

    // Repeated reset is safe
    const reset2 = await makeRequest(server, 'POST', '/events/e2e/reset', {});
    expect(reset2.status).toBe(200);
    expect(reset2.json.confirmed_count).toBe(400);
    expect(reset2.json.input_version).toBe(reset1.json.input_version + 1);

    // Optimizer succeeds on restored 400-guest dataset
    const resetOpt = await makeRequest(server, 'POST', '/events/e2e/optimize', { seed: 42, time_limit_seconds: 15 });
    expect(resetOpt.status).toBe(202);
    const resetJob = await waitForJob(resetOpt.json.job_id, 350);
    expect(resetJob.status).toBe('COMPLETED');
    expect(resetJob.validated).toBe(true);
    expect(resetJob.metrics.assigned_guests).toBe(400);
  }, 60000);
});
