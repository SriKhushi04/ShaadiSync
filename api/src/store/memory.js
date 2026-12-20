'use strict';

class MemoryStore {
  constructor() {
    this.events = new Map();
    this.inputs = new Map(); // `${eventId}:${version}` -> bundle
    this.plans = new Map(); // `${eventId}:${planVersion}` -> plan
    this.jobs = new Map();
  }

  async putInput(eventId, inputBundle, expectedVersion) {
    const existing = this.events.get(eventId) || {
      event_id: eventId,
      input_version: 0,
      latest_plan_version: 0,
      next_plan_version: 0,
      approved_plan_version: null,
      approved_at: null,
    };
    if (expectedVersion !== undefined && existing.input_version !== expectedVersion) return null;
    const inputVersion = existing.input_version + 1;
    const now = new Date().toISOString();
    const updated = {
      ...existing,
      input_version: inputVersion,
      venue_id: inputBundle.venue.venue_id,
      guest_count: inputBundle.guest_count,
      confirmed_count: inputBundle.confirmed_count,
      updated_at: now,
    };
    this.events.set(eventId, updated);
    this.inputs.set(`${eventId}:${inputVersion}`, {
      guests_csv: inputBundle.guests_csv,
      venue: inputBundle.venue,
      relationships: inputBundle.relationships,
      input_version: inputVersion,
      stored_at: now,
    });
    return updated;
  }

  async resetEvent(eventId, inputBundle) {
    const existing = this.events.get(eventId) || {
      event_id: eventId,
      input_version: 0,
      latest_plan_version: 0,
      next_plan_version: 0,
      approved_plan_version: null,
      approved_at: null,
    };
    const inputVersion = existing.input_version + 1;
    const now = new Date().toISOString();
    const updated = {
      ...existing,
      input_version: inputVersion,
      latest_plan_version: 0,
      approved_plan_version: null,
      approved_at: null,
      venue_id: inputBundle.venue.venue_id,
      guest_count: inputBundle.guest_count,
      confirmed_count: inputBundle.confirmed_count,
      updated_at: now,
    };
    this.events.set(eventId, updated);
    this.inputs.set(`${eventId}:${inputVersion}`, {
      guests_csv: inputBundle.guests_csv,
      venue: inputBundle.venue,
      relationships: inputBundle.relationships,
      input_version: inputVersion,
      stored_at: now,
    });
    return updated;
  }

  async getEvent(eventId) {
    return this.events.get(eventId) || null;
  }

  async getInput(eventId, version) {
    const ev = this.events.get(eventId);
    if (!ev) return null;
    const v = version || ev.input_version;
    return this.inputs.get(`${eventId}:${v}`) || null;
  }

  async createJob(eventId, mode, inputVersion, previousPlanVersion = null) {
    const ev = this.events.get(eventId);
    if (!ev) throw new Error(`Event ${eventId} not found`);
    const planVersion = ev.next_plan_version + 1;
    ev.next_plan_version = planVersion;
    const jobId = `job-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const now = new Date().toISOString();
    const job = {
      job_id: jobId,
      event_id: eventId,
      mode,
      status: 'QUEUED',
      input_version: inputVersion,
      plan_version: planVersion,
      previous_plan_version: previousPlanVersion,
      solver_status: null,
      validated: null,
      shortages: [],
      validation_errors: [],
      metrics: null,
      error: null,
      created_at: now,
      updated_at: now,
    };
    this.jobs.set(jobId, job);
    return job;
  }

  async updateJob(jobId, patch) {
    const job = this.jobs.get(jobId);
    if (!job) return null;
    Object.assign(job, patch, { updated_at: new Date().toISOString() });
    return job;
  }

  async getJob(jobId) {
    const job = this.jobs.get(jobId);
    if (!job) return null;
    const event = this.events.get(job.event_id);
    if (event.input_version !== job.input_version || event.latest_plan_version > job.plan_version) {
      return { ...job, status: 'SUPERSEDED' };
    }
    return job;
  }

  async saveValidatedPlan(eventId, plan) {
    if (!plan || plan.validated !== true || !['OPTIMAL', 'FEASIBLE'].includes(plan.solver_status)) {
      throw new Error('Refusing to publish an unvalidated or non-feasible plan');
    }
    const ev = this.events.get(eventId);
    if (!ev) throw new Error(`Event ${eventId} not found`);
    const stored = {
      ...plan,
      approved: false,
      approved_at: null,
      created_at: new Date().toISOString(),
    };
    this.plans.set(`${eventId}:${plan.plan_version}`, stored);
    if (plan.input_version === ev.input_version && plan.plan_version > ev.latest_plan_version) {
      ev.latest_plan_version = plan.plan_version;
      ev.updated_at = new Date().toISOString();
    }
    return stored;
  }

  async getPlan(eventId, planVersion) {
    return this.plans.get(`${eventId}:${planVersion}`) || null;
  }

  async getLatestPlan(eventId) {
    const ev = this.events.get(eventId);
    if (!ev || !ev.latest_plan_version) return null;
    return this.plans.get(`${eventId}:${ev.latest_plan_version}`) || null;
  }

  async approvePlan(eventId, planVersion) {
    const ev = this.events.get(eventId);
    if (!ev) {
      return { status: 404, error: `Event ${eventId} not found` };
    }
    const plan = this.plans.get(`${eventId}:${planVersion}`);
    if (!plan) {
      return { status: 404, error: `Plan version ${planVersion} not found for event ${eventId}` };
    }
    if (!plan.validated) {
      return { status: 409, error: `Plan version ${planVersion} is not validated` };
    }
    if (plan.input_version !== ev.input_version) {
      return {
        status: 409,
        error: `Plan version ${planVersion} is stale (built for input v${plan.input_version}, current input is v${ev.input_version})`,
      };
    }
    if (plan.plan_version !== ev.latest_plan_version) {
      return {
        status: 409,
        error: `Plan version ${planVersion} is superseded by plan version ${ev.latest_plan_version}`,
      };
    }
    const now = new Date().toISOString();
    plan.approved = true;
    plan.approved_at = now;
    ev.approved_plan_version = planVersion;
    ev.approved_at = now;
    ev.updated_at = now;
    return { status: 200, plan };
  }
}

module.exports = { MemoryStore };
