'use strict';

const http = require('http');
const { createApp } = require('../src/app');
const { MemoryStore } = require('../src/store/memory');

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
});
