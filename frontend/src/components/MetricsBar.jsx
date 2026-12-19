import React from 'react';

export default function MetricsBar({ plan, inputVersion, approvedPlanVersion, activeJob }) {
  const m = plan?.metrics || {};
  const solver = m.solver || {};
  const isStale = Boolean(plan && inputVersion && plan.input_version !== inputVersion);
  const isApproved = Boolean(plan && approvedPlanVersion === plan.plan_version && !isStale);

  const statusTone = {
    OPTIMAL: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
    FEASIBLE: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    INFEASIBLE: 'bg-red-500/20 text-red-300 border-red-500/40',
    UNKNOWN: 'bg-slate-700/60 text-slate-300 border-slate-600',
    MODEL_INVALID: 'bg-red-500/20 text-red-300 border-red-500/40',
  };

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold tracking-wide text-slate-200 uppercase">
          Plan Status
        </h2>
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {plan && (
            <span
              className={`rounded-full border px-2 py-0.5 font-mono font-semibold ${
                statusTone[plan.solver_status] || statusTone.UNKNOWN
              }`}
            >
              {plan.solver_status}
            </span>
          )}
          {plan?.validated && (
            <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-emerald-300">
              Validated
            </span>
          )}
          {isApproved && (
            <span className="rounded-full border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 text-sky-300">
              Approved
            </span>
          )}
          {isStale && (
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-amber-300">
              Stale (input v{inputVersion})
            </span>
          )}
        </div>
      </div>

      {activeJob && ['QUEUED', 'RUNNING'].includes(activeJob.status) && (
        <div className="mb-3 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-3 py-2 text-xs text-indigo-200">
          Solver job <span className="font-mono">{activeJob.job_id}</span> ({activeJob.mode}) is{' '}
          <span className="font-semibold">{activeJob.status}</span>...
        </div>
      )}

      {!plan ? (
        <p className="text-sm text-slate-400">
          No validated plan published yet. Click <span className="text-amber-300">Optimize</span> to
          seat confirmed guests.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-2.5 text-xs">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
            <div className="text-slate-400">Confirmed Seated</div>
            <div className="mt-0.5 text-lg font-semibold text-slate-100">
              {m.assigned_guests ?? 0}
              <span className="ml-1 text-xs font-normal text-slate-400">
                / {m.usable_capacity ?? 0} cap
              </span>
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
            <div className="text-slate-400">Unmet Avoid-Draught</div>
            <div className="mt-0.5 text-lg font-semibold text-amber-300">
              {m.unmet_avoid_draught ?? 0}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
            <div className="text-slate-400">Family Splits</div>
            <div className="mt-0.5 text-lg font-semibold text-slate-100">
              {m.family_splits ?? 0}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
            <div className="text-slate-400">Friend Pairs Seated</div>
            <div className="mt-0.5 text-lg font-semibold text-slate-100">
              {m.friend_pairs_satisfied ?? 0}
              <span className="ml-1 text-xs font-normal text-slate-400">
                / {m.friend_pairs_total ?? 0}
              </span>
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
            <div className="text-slate-400">Repair Moves</div>
            <div className="mt-0.5 text-lg font-semibold text-emerald-300">
              {m.moved_guests ?? 0}
              <span className="ml-1 text-xs font-normal text-slate-400">
                (cost {m.weighted_move_cost ?? 0})
              </span>
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
            <div className="text-slate-400">Solver Runtime</div>
            <div className="mt-0.5 text-lg font-semibold text-slate-100">
              {solver.elapsed_seconds !== undefined ? `${solver.elapsed_seconds}s` : '—'}
              <span className="ml-1 text-xs font-normal text-slate-400">
                seed {solver.seed ?? '—'}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
