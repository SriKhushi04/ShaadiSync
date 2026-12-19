'use strict';

const serverless = require('serverless-http');
const { createApp } = require('./app');
const { createStoreFromEnv } = require('./store');
const { createSolverRunnerFromEnv } = require('./solverRunner');

const store = createStoreFromEnv();
const solverRunner = createSolverRunnerFromEnv(store);
const app = createApp({ store, solverRunner });

module.exports.handler = serverless(app);
