'use strict';

const { MemoryStore } = require('./memory');
const { AwsStore } = require('./aws');

function createStoreFromEnv() {
  if (process.env.EVENTS_TABLE && process.env.PLANS_BUCKET) {
    return new AwsStore({
      tableName: process.env.EVENTS_TABLE,
      bucketName: process.env.PLANS_BUCKET,
      region: process.env.AWS_REGION || 'ap-south-1',
    });
  }
  return new MemoryStore();
}

module.exports = { createStoreFromEnv, MemoryStore, AwsStore };
