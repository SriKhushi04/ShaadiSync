'use strict';

const path = require('path');
const fs = require('fs');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const runFile = promisify(execFile);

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
  const { LambdaClient, InvokeCommand } = require('@aws-sdk/client-lambda');
  const lambda = new LambdaClient({ region: region || process.env.AWS_REGION || 'ap-south-1' });
  return async function dispatchLambda({ job, input, previousPlan, options }) {
    const payload = {
      job_id: job.job_id,
      event_id: job.event_id,
      mode: job.mode,
      input_version: job.input_version,
      plan_version: job.plan_version,
      previous_plan_version: job.previous_plan_version || null,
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

        const task = runFile(py, ['-X', 'utf8', '-m', 'solver.handler', '--payload-json', '-'], {
          cwd: repoRoot,
          timeout: (payload.time_limit_seconds + 10) * 1000,
          maxBuffer: 10 * 1024 * 1024,
          windowsHide: true,
        });
        // An early process exit can close stdin before the payload finishes writing.
        let writeError;
        task.child.stdin.on('error', (err) => { writeError = err; });
        task.child.stdin.end(JSON.stringify(payload));

        const { stdout } = await task;
        if (writeError) throw writeError;
        const plan = JSON.parse(stdout);
        if (plan.input_version !== job.input_version || plan.plan_version !== job.plan_version) {
          throw new Error('Solver returned a result for a different input or plan version');
        }
        const valid = plan.validated === true && ['OPTIMAL', 'FEASIBLE'].includes(plan.solver_status);
        if (valid) {
          await store.saveValidatedPlan(job.event_id, { ...plan, previous_plan_version: job.previous_plan_version });
        }
        await store.updateJob(job.job_id, {
          status: valid ? 'COMPLETED' : 'FAILED',
          solver_status: plan.solver_status,
          validated: valid,
          shortages: plan.shortages || [],
          validation_errors: plan.validation_errors || [],
          metrics: plan.metrics || null,
          error: plan.error || null,
        });
      } catch (err) {
        let message = err.stderr?.trim().split(/\r?\n/).pop() || err.message;
        if (err.code === 'ERR_CHILD_PROCESS_STDIO_MAXBUFFER') message = 'Solver output exceeded the size limit.';
        else if (err.killed) message = 'Solver timed out. Retry the job.';
        else if (err.code === 'ENOENT') message = 'Python interpreter missing. Check SOLVER_PYTHON.';
        else if (err.stdout) {
          try {
            message = JSON.parse(err.stdout).error || message;
          } catch {
            // Keep the process error when stdout is incomplete.
          }
        }
        await store.updateJob(job.job_id, {
          status: 'FAILED',
          validated: false,
          error: message.slice(0, 500),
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
