'use strict';

const express = require('express');
const { loadDemoInput } = require('./demoDataset');
const { parseGuests, validateEventInput } = require('./validation');

function clampTimeLimit(raw) {
  if (raw === undefined || raw === null) return 20;
  const n = Number(raw);
  if (!Number.isFinite(n) || n <= 0) return 20;
  return Math.min(30, Math.max(15, n));
}

function createApp({ store, solverRunner }) {
  const app = express();
  app.use(express.json({ limit: '5mb' }));

  // Minimal CORS middleware for Amplify / Vite local dev
  app.use((req, res, next) => {
    res.setHeader('Access-Control-Allow-Origin', process.env.CORS_ORIGIN || '*');
    res.setHeader('Access-Control-Allow-Methods', 'GET,POST,PUT,OPTIONS');
    res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
    if (req.method === 'OPTIONS') {
      return res.sendStatus(204);
    }
    return next();
  });

  app.get('/health', (_req, res) => {
    res.json({ ok: true, service: 'shaadisync-api' });
  });

  // Helper endpoint so UI can inspect current venue/guests/version metadata
  app.get('/events/:id/input', async (req, res, next) => {
    try {
      const eventId = req.params.id;
      const ev = await store.getEvent(eventId);
      if (!ev) return res.status(404).json({ error: `Event ${eventId} not found` });
      const input = await store.getInput(eventId, ev.input_version);
      if (!input) return res.status(404).json({ error: `Input not found for event ${eventId}` });
      const { guests, csv } = parseGuests(input.guests_csv);
      return res.json({
        event_id: eventId,
        input_version: ev.input_version,
        latest_plan_version: ev.latest_plan_version || 0,
        approved_plan_version: ev.approved_plan_version || null,
        venue: input.venue,
        relationships: input.relationships,
        guests_csv: csv,
        guests,
        guest_count: ev.guest_count,
        confirmed_count: ev.confirmed_count,
      });
    } catch (err) {
      return next(err);
    }
  });

  app.post('/events/:id/input/preview', (req, res) => {
    try {
      const { guests_csv, venue, relationships, guest_count, confirmed_count } = validateEventInput(req.body);
      return res.json({ guests_csv, venue, relationships, guest_count, confirmed_count });
    } catch (err) {
      return res.status(400).json({ error: err.message });
    }
  });

  // Restore original 400-guest, 42-table demo dataset and clear prior plan/approval pointers
  app.post('/events/:id/reset', async (req, res, next) => {
    try {
      const eventId = req.params.id;
      const demo = loadDemoInput();
      const ev = await store.resetEvent(eventId, demo);
      return res.status(200).json({
        event_id: eventId,
        input_version: ev.input_version,
        latest_plan_version: 0,
        approved_plan_version: null,
        venue_id: demo.venue.venue_id,
        venue: demo.venue,
        relationships: demo.relationships,
        guests_csv: demo.guests_csv,
        guests: demo.guests,
        guest_count: demo.guest_count,
        confirmed_count: demo.confirmed_count,
      });
    } catch (err) {
      return next(err);
    }
  });

  // Contract: PUT /events/{id}/input
  app.put('/events/:id/input', async (req, res, next) => {
    try {
      const eventId = req.params.id;
      let validated;
      try {
        validated = validateEventInput(req.body);
      } catch (err) {
        return res.status(400).json({ error: err.message });
      }
      const expected = req.body.expected_input_version;
      if (expected !== undefined && (!Number.isSafeInteger(expected) || expected < 0)) {
        return res.status(400).json({ error: 'expected_input_version must be a non-negative integer' });
      }
      const ev = await store.putInput(eventId, validated, expected);
      if (!ev) return res.status(409).json({ error: 'Another edit was saved. Reload the event and retry your change.' });
      return res.status(200).json({
        event_id: eventId,
        input_version: ev.input_version,
        venue_id: validated.venue.venue_id,
        guests: validated.guests,
        guests_csv: validated.guests_csv,
        venue: validated.venue,
        relationships: validated.relationships,
        guest_count: validated.guest_count,
        confirmed_count: validated.confirmed_count,
      });
    } catch (err) {
      return next(err);
    }
  });

  // Contract: POST /events/{id}/optimize -> 202 + job_id
  app.post('/events/:id/optimize', async (req, res, next) => {
    try {
      const eventId = req.params.id;
      const ev = await store.getEvent(eventId);
      if (!ev || !ev.input_version) {
        return res.status(404).json({ error: `No input uploaded for event ${eventId}` });
      }
      if (req.body?.expected_input_version !== undefined && req.body.expected_input_version !== ev.input_version) {
        return res.status(409).json({ error: 'Event inputs changed. Reload before optimizing.' });
      }
      const input = await store.getInput(eventId, ev.input_version);
      const job = await store.createJob(eventId, 'optimize', ev.input_version, null);
      const body = req.body || {};
      await solverRunner({
        job,
        input,
        previousPlan: null,
        options: {
          time_limit_seconds: clampTimeLimit(body.time_limit_seconds),
          seed: Number.isInteger(body.seed) ? body.seed : 42,
        },
      });
      return res.status(202).json({
        job_id: job.job_id,
        event_id: eventId,
        mode: 'optimize',
        input_version: job.input_version,
        plan_version: job.plan_version,
        status: job.status,
      });
    } catch (err) {
      return next(err);
    }
  });

  // Contract: POST /events/{id}/repair -> 202 + job_id
  app.post('/events/:id/repair', async (req, res, next) => {
    try {
      const eventId = req.params.id;
      const ev = await store.getEvent(eventId);
      if (!ev || !ev.input_version) {
        return res.status(404).json({ error: `No input uploaded for event ${eventId}` });
      }
      const body = req.body || {};
      if (body.expected_input_version !== undefined && body.expected_input_version !== ev.input_version) {
        return res.status(409).json({ error: 'Event inputs changed. Reload before repairing.' });
      }
      if (body.previous_plan_version != null &&
          (!Number.isSafeInteger(body.previous_plan_version) || body.previous_plan_version < 1)) {
        return res.status(400).json({ error: 'previous_plan_version must be a positive integer' });
      }
      const prevVersion = body.previous_plan_version ?? ev.approved_plan_version ?? ev.latest_plan_version;
      if (body.expected_baseline_version !== undefined && body.expected_baseline_version !== prevVersion) {
        return res.status(409).json({ error: 'The repair baseline changed. Reload the event before repairing.' });
      }
      if (!prevVersion) {
        return res.status(409).json({
          error: `Event ${eventId} has no validated plan to repair yet; run optimize first`,
        });
      }
      const previousPlan = await store.getPlan(eventId, prevVersion);
      if (!previousPlan || !previousPlan.validated) {
        return res.status(409).json({
          error: `Previous plan version ${prevVersion} is not available or not validated`,
        });
      }
      const input = await store.getInput(eventId, ev.input_version);
      const job = await store.createJob(eventId, 'repair', ev.input_version, prevVersion);
      await solverRunner({
        job,
        input,
        previousPlan,
        options: {
          time_limit_seconds: clampTimeLimit(body.time_limit_seconds),
          seed: Number.isInteger(body.seed) ? body.seed : 42,
        },
      });
      return res.status(202).json({
        job_id: job.job_id,
        event_id: eventId,
        mode: 'repair',
        input_version: job.input_version,
        plan_version: job.plan_version,
        previous_plan_version: prevVersion,
        status: job.status,
      });
    } catch (err) {
      return next(err);
    }
  });

  // Contract: GET /jobs/{id}
  app.get('/jobs/:id', async (req, res, next) => {
    try {
      const job = await store.getJob(req.params.id);
      if (!job) {
        return res.status(404).json({ error: `Job ${req.params.id} not found` });
      }
      return res.json(job);
    } catch (err) {
      return next(err);
    }
  });

  // Contract: GET /events/{id}/plans/latest
  app.get('/events/:id/plans/latest', async (req, res, next) => {
    try {
      const plan = await store.getLatestPlan(req.params.id);
      if (!plan) {
        return res.status(404).json({ error: `No validated plan available for event ${req.params.id}` });
      }
      return res.json(plan);
    } catch (err) {
      return next(err);
    }
  });

  app.get('/events/:id/plans/:v', async (req, res, next) => {
    try {
      const { id, v } = req.params;
      const version = v === 'approved' ? (await store.getEvent(id))?.approved_plan_version : Number(v);
      if (v !== 'approved' && (!Number.isSafeInteger(version) || version <= 0)) {
        return res.status(400).json({ error: 'Plan version must be a positive integer' });
      }
      const plan = version && await store.getPlan(id, version);
      if (!plan) return res.status(404).json({ error: 'Plan unavailable' });
      return res.json(plan);
    } catch (err) {
      return next(err);
    }
  });

  // Contract: POST /events/{id}/plans/{v}/approve (409 if stale)
  app.post('/events/:id/plans/:v/approve', async (req, res, next) => {
    try {
      const planVersion = Number(req.params.v);
      if (!Number.isInteger(planVersion) || planVersion <= 0) {
        return res.status(400).json({ error: 'Plan version must be a positive integer' });
      }
      const result = await store.approvePlan(req.params.id, planVersion);
      if (result.status !== 200) {
        return res.status(result.status).json({ error: result.error });
      }
      return res.status(200).json({
        event_id: req.params.id,
        plan_version: result.plan.plan_version,
        input_version: result.plan.input_version,
        approved: true,
        approved_at: result.plan.approved_at,
      });
    } catch (err) {
      return next(err);
    }
  });

  app.use((err, _req, res, _next) => {
    // eslint-disable-next-line no-console
    console.error('API error:', err);
    res.status(500).json({ error: 'Internal server error' });
  });

  return app;
}

module.exports = { createApp, clampTimeLimit };
