'use strict';

const { DynamoDBClient } = require('@aws-sdk/client-dynamodb');
const {
  DynamoDBDocumentClient,
  GetCommand,
  PutCommand,
  UpdateCommand,
} = require('@aws-sdk/lib-dynamodb');
const { S3Client, GetObjectCommand, PutObjectCommand } = require('@aws-sdk/client-s3');

async function streamToString(body) {
  const chunks = [];
  for await (const chunk of body) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  return Buffer.concat(chunks).toString('utf-8');
}

function parseJsonField(value, fallback) {
  if (value === undefined || value === null || value === '') return fallback;
  if (typeof value === 'string') {
    try {
      return JSON.parse(value);
    } catch {
      return fallback;
    }
  }
  return value;
}

class AwsStore {
  constructor({ tableName, bucketName, region }) {
    this.tableName = tableName;
    this.bucketName = bucketName;
    const ddb = new DynamoDBClient({ region });
    this.doc = DynamoDBDocumentClient.from(ddb);
    this.s3 = new S3Client({ region });
  }

  async putInput(eventId, inputBundle, expectedVersion) {
    const now = new Date().toISOString();
    const params = {
      TableName: this.tableName,
      Key: { pk: `EVENT#${eventId}`, sk: 'META' },
      UpdateExpression:
        'SET input_version = if_not_exists(input_version, :zero) + :one, ' +
        'latest_plan_version = if_not_exists(latest_plan_version, :zero), ' +
        'next_plan_version = if_not_exists(next_plan_version, :zero), ' +
        'venue_id = :vid, guest_count = :gc, confirmed_count = :cc, updated_at = :now',
      ExpressionAttributeValues: {
        ':zero': 0,
        ':one': 1,
        ':vid': inputBundle.venue.venue_id,
        ':gc': inputBundle.guest_count,
        ':cc': inputBundle.confirmed_count,
        ':now': now,
      },
      ReturnValues: 'ALL_NEW',
    };
    if (expectedVersion === 0) {
      params.ConditionExpression = 'attribute_not_exists(input_version)';
    } else if (expectedVersion !== undefined) {
      params.ConditionExpression = 'input_version = :expected';
      params.ExpressionAttributeValues[':expected'] = expectedVersion;
    }
    let res;
    try {
      res = await this.doc.send(new UpdateCommand(params));
    } catch (err) {
      if (err.name === 'ConditionalCheckFailedException') return null;
      throw err;
    }
    const meta = res.Attributes;
    const key = `events/${eventId}/inputs/v${meta.input_version}.json`;
    await this.s3.send(
      new PutObjectCommand({
        Bucket: this.bucketName,
        Key: key,
        Body: JSON.stringify({
          guests_csv: inputBundle.guests_csv,
          venue: inputBundle.venue,
          relationships: inputBundle.relationships,
          input_version: meta.input_version,
          stored_at: now,
        }),
        ContentType: 'application/json',
      })
    );
    return { ...meta, event_id: eventId, input_s3_key: key };
  }

  async resetEvent(eventId, inputBundle) {
    const now = new Date().toISOString();
    const res = await this.doc.send(
      new UpdateCommand({
        TableName: this.tableName,
        Key: { pk: `EVENT#${eventId}`, sk: 'META' },
        UpdateExpression:
          'SET input_version = if_not_exists(input_version, :zero) + :one, ' +
          'latest_plan_version = :zero, ' +
          'next_plan_version = if_not_exists(next_plan_version, :zero), ' +
          'venue_id = :vid, guest_count = :gc, confirmed_count = :cc, updated_at = :now ' +
          'REMOVE approved_plan_version, approved_at',
        ExpressionAttributeValues: {
          ':zero': 0,
          ':one': 1,
          ':vid': inputBundle.venue.venue_id,
          ':gc': inputBundle.guest_count,
          ':cc': inputBundle.confirmed_count,
          ':now': now,
        },
        ReturnValues: 'ALL_NEW',
      })
    );
    const meta = res.Attributes;
    const key = `events/${eventId}/inputs/v${meta.input_version}.json`;
    await this.s3.send(
      new PutObjectCommand({
        Bucket: this.bucketName,
        Key: key,
        Body: JSON.stringify({
          guests_csv: inputBundle.guests_csv,
          venue: inputBundle.venue,
          relationships: inputBundle.relationships,
          input_version: meta.input_version,
          stored_at: now,
        }),
        ContentType: 'application/json',
      })
    );
    return {
      ...meta,
      event_id: eventId,
      approved_plan_version: null,
      approved_at: null,
      input_s3_key: key,
    };
  }

  async getEvent(eventId) {
    const res = await this.doc.send(
      new GetCommand({
        TableName: this.tableName,
        Key: { pk: `EVENT#${eventId}`, sk: 'META' },
      })
    );
    if (!res.Item) return null;
    return { ...res.Item, event_id: eventId };
  }

  async getInput(eventId, version) {
    const ev = await this.getEvent(eventId);
    if (!ev) return null;
    const v = version || ev.input_version;
    const key = `events/${eventId}/inputs/v${v}.json`;
    const obj = await this.s3.send(new GetObjectCommand({ Bucket: this.bucketName, Key: key }));
    return JSON.parse(await streamToString(obj.Body));
  }

  async createJob(eventId, mode, inputVersion, previousPlanVersion = null) {
    const res = await this.doc.send(
      new UpdateCommand({
        TableName: this.tableName,
        Key: { pk: `EVENT#${eventId}`, sk: 'META' },
        UpdateExpression: 'SET next_plan_version = if_not_exists(next_plan_version, :zero) + :one',
        ExpressionAttributeValues: { ':zero': 0, ':one': 1 },
        ReturnValues: 'ALL_NEW',
      })
    );
    const planVersion = res.Attributes.next_plan_version;
    const jobId = `job-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const now = new Date().toISOString();
    const job = {
      pk: `JOB#${jobId}`,
      sk: 'META',
      job_id: jobId,
      event_id: eventId,
      mode,
      status: 'QUEUED',
      input_version: inputVersion,
      plan_version: planVersion,
      previous_plan_version: previousPlanVersion,
      input_s3_key: `events/${eventId}/inputs/v${inputVersion}.json`,
      previous_plan_s3_key: previousPlanVersion
        ? `events/${eventId}/plans/v${previousPlanVersion}.json`
        : null,
      solver_status: null,
      validated: null,
      shortages: '[]',
      validation_errors: '[]',
      metrics: null,
      created_at: now,
      updated_at: now,
    };
    await this.doc.send(new PutCommand({ TableName: this.tableName, Item: job }));
    return {
      ...job,
      shortages: [],
      validation_errors: [],
    };
  }

  async updateJob(jobId, patch) {
    // Primarily updated by solver Lambda in AWS mode
    const names = {};
    const values = { ':now': new Date().toISOString() };
    const sets = ['updated_at = :now'];
    Object.entries(patch).forEach(([k, v], i) => {
      names[`#k${i}`] = k;
      values[`:v${i}`] =
        typeof v === 'object' && v !== null ? JSON.stringify(v) : v;
      sets.push(`#k${i} = :v${i}`);
    });
    const res = await this.doc.send(
      new UpdateCommand({
        TableName: this.tableName,
        Key: { pk: `JOB#${jobId}`, sk: 'META' },
        UpdateExpression: `SET ${sets.join(', ')}`,
        ExpressionAttributeNames: names,
        ExpressionAttributeValues: values,
        ReturnValues: 'ALL_NEW',
      })
    );
    return res.Attributes;
  }

  async getJob(jobId) {
    const res = await this.doc.send(
      new GetCommand({
        TableName: this.tableName,
        Key: { pk: `JOB#${jobId}`, sk: 'META' },
      })
    );
    if (!res.Item) return null;
    const item = res.Item;
    return {
      job_id: item.job_id,
      event_id: item.event_id,
      mode: item.mode,
      status: item.status,
      input_version: item.input_version,
      plan_version: item.plan_version,
      previous_plan_version: item.previous_plan_version || null,
      solver_status: item.solver_status || null,
      validated: item.validated ?? null,
      shortages: parseJsonField(item.shortages, []),
      validation_errors: parseJsonField(item.validation_errors, []),
      metrics: parseJsonField(item.metrics, null),
      error: item.error || null,
      created_at: item.created_at,
      updated_at: item.updated_at,
    };
  }

  async saveValidatedPlan() {
    throw new Error('In AWS mode, plans are saved directly by the solver Lambda');
  }

  async getPlan(eventId, planVersion) {
    const key = `events/${eventId}/plans/v${planVersion}.json`;
    try {
      const obj = await this.s3.send(new GetObjectCommand({ Bucket: this.bucketName, Key: key }));
      const plan = JSON.parse(await streamToString(obj.Body));
      const meta = await this.doc.send(
        new GetCommand({
          TableName: this.tableName,
          Key: { pk: `EVENT#${eventId}`, sk: `PLAN#${String(planVersion).padStart(8, '0')}` },
        })
      );
      return {
        ...plan,
        approved: Boolean(meta.Item && meta.Item.approved),
        approved_at: (meta.Item && meta.Item.approved_at) || null,
      };
    } catch (err) {
      if (err.name === 'NoSuchKey') return null;
      throw err;
    }
  }

  async getLatestPlan(eventId) {
    const ev = await this.getEvent(eventId);
    if (!ev || !ev.latest_plan_version) return null;
    return this.getPlan(eventId, ev.latest_plan_version);
  }

  async approvePlan(eventId, planVersion) {
    const ev = await this.getEvent(eventId);
    if (!ev) return { status: 404, error: `Event ${eventId} not found` };
    const plan = await this.getPlan(eventId, planVersion);
    if (!plan) return { status: 404, error: `Plan version ${planVersion} not found` };
    if (!plan.validated) return { status: 409, error: `Plan version ${planVersion} is not validated` };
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
    try {
      await this.doc.send(
        new UpdateCommand({
          TableName: this.tableName,
          Key: { pk: `EVENT#${eventId}`, sk: 'META' },
          UpdateExpression: 'SET approved_plan_version = :pv, approved_at = :now, updated_at = :now',
          ConditionExpression: 'input_version = :iv AND latest_plan_version = :pv',
          ExpressionAttributeValues: {
            ':pv': planVersion,
            ':iv': plan.input_version,
            ':now': now,
          },
        })
      );
    } catch (err) {
      if (err.name === 'ConditionalCheckFailedException') {
        return { status: 409, error: `Plan version ${planVersion} became stale during approval` };
      }
      throw err;
    }
    await this.doc.send(
      new UpdateCommand({
        TableName: this.tableName,
        Key: { pk: `EVENT#${eventId}`, sk: `PLAN#${String(planVersion).padStart(8, '0')}` },
        UpdateExpression: 'SET approved = :true, approved_at = :now',
        ExpressionAttributeValues: { ':true': true, ':now': now },
      })
    );
    return { status: 200, plan: { ...plan, approved: true, approved_at: now } };
  }
}

module.exports = { AwsStore };
