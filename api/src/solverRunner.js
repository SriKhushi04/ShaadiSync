'use strict';

const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');
const { LambdaClient, InvokeCommand } = require('@aws-sdk/client-lambda');

function defaultPythonPath() {
  if (process.env.SOLVER_PYTHON) return process.env.SOLVER_PYTHON;
  const repoRoot = path.resolve(__dirname, '..', '..');
  const winVenv = path.join(repoRoot, 'solver', '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(winVenv)) return winVenv;
  const unixVenv = path.join(repoRoot, 'solver', '.venv', 'bin', 'python');
  if (fs.existsSync(unixVenv)) return unixVenv;
  return 'python';
}

function createLambdaRunner({ functionName, region }) {
  const lambda = new LambdaClient({ region: region || process.env.AWS_REGION || 'ap-south-1' });
  return async function dispatchLambda({ job, input, previousPlan, options }) {
    const payload = {
      job_id: job.job_id,
      event_id: job.event_id,
      mode: job.mode,
      input_version: job.input_version,
      plan_version: job.plan_version,
      input_s3_key: job.input_s3_key,
      previous_plan_s3_key: job.previous_plan_s3_key || null,
      time_limit_seconds: options.time_limit_seconds || 20,
      seed: options.seed ?? 42,
    };
    await lambda.send(
      new InvokeCommand({
        FunctionName: functionName,
        InvocationType: 'Event', // Asynchronous invocation
        Payload: Buffer.from(JSON.stringify(payload)),
      })
    );
  };
}

function createLocalSubprocessRunner({ store, pythonBin } = {}) {
  const repoRoot = path.resolve(__dirname, '..', '..');
  const py = pythonBin || defaultPythonPath();

  return async function dispatchLocal({ job, input, previousPlan, options }) {
    setImmediate(async () => {
      try {
        await store.updateJob(job.job_id, { status: 'RUNNING' });
        const payload = {
          guests_csv: input.guests_csv,
          venue: input.venue,
          relationships: input.relationships,
          input_version: job.input_version,
          plan_version: job.plan_version,
          mode: job.mode,
          previous_assignments: previousPlan ? previousPlan.assignments : null,
          time_limit_seconds: options.time_limit_seconds || 20,
          seed: options.seed ?? 42,
        };

        const child = spawn(py, ['-m', 'solver.handler', '--payload-json', '-'], {
          cwd: repoRoot,
          stdio: ['pipe', 'pipe', 'pipe'],
        });

        let stdout = '';
        let stderr = '';
        child.stdout.on('data', (chunk) => {
          stdout += chunk.toString('utf-8');
        });
        child.stderr.on('data', (chunk) => {
          stderr += chunk.toString('utf-8');
        });

        child.on('error', async (err) => {
          await store.updateJob(job.job_id, {
            status: 'FAILED',
            error: `Failed to start solver subprocess: ${err.message}`,
          });
        });

        child.on('close', async (code) => {
          if (code !== 0) {
            await store.updateJob(job.job_id, {
              status: 'FAILED',
              error: `Solver exited with code ${code}: ${stderr.slice(0, 500)}`,
            });
            return;
          }
          try {
            const plan = JSON.parse(stdout);
            if (plan.validated === true && ['OPTIMAL', 'FEASIBLE'].includes(plan.solver_status)) {
              await store.saveValidatedPlan(job.event_id, plan);
            }
            await store.updateJob(job.job_id, {
              status: plan.validated ? 'COMPLETED' : 'FAILED',
              solver_status: plan.solver_status,
              validated: Boolean(plan.validated),
              shortages: plan.shortages || [],
              validation_errors: plan.validation_errors || [],
              metrics: plan.metrics || null,
            });
          } catch (parseErr) {
            await store.updateJob(job.job_id, {
              status: 'FAILED',
              error: `Invalid JSON from solver: ${parseErr.message}`,
            });
          }
        });

        child.stdin.write(JSON.stringify(payload));
        child.stdin.end();
      } catch (err) {
        await store.updateJob(job.job_id, {
          status: 'FAILED',
          error: err.message,
        });
      }
    });
  };
}

function createSolverRunnerFromEnv(store) {
  if (process.env.SOLVER_FUNCTION_NAME) {
    return createLambdaRunner({
      functionName: process.env.SOLVER_FUNCTION_NAME,
      region: process.env.AWS_REGION,
    });
  }
  return createLocalSubprocessRunner({ store });
}

module.exports = {
  createLambdaRunner,
  createLocalSubprocessRunner,
  createSolverRunnerFromEnv,
};
