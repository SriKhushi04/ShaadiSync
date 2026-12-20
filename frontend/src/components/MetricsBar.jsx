import React from 'react';

export default function MetricsBar({ plan, inputVersion, approvedPlanVersion, activeJob }) {
  const m = plan?.metrics || {};
  const solver = m.solver || {};
  const isStale = Boolean(plan && inputVersion && plan.input_version !== inputVersion);
  const isApproved = Boolean(plan && approvedPlanVersion === plan.plan_version && !isStale);

  const statusTone = {
    OPTIMAL: 'bg-[#e3eee6] text-[#103e33] border-[#a6c1ae]',
    FEASIBLE: 'bg-amber-500/20 text-[#913412] border-amber-500/40',
    INFEASIBLE: 'bg-red-500/20 text-[#913412] border-red-500/40',
    UNKNOWN: 'bg-slate-700/60 text-[#4c6059] border-slate-600',
    MODEL_INVALID: 'bg-red-500/20 text-[#913412] border-red-500/40',
  };

  return (
    <div className="rounded-xl border border-[#dde3db] bg-white p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold tracking-wide text-[#17473c] uppercase">
          Plan Status
        </h2>
        <div className="flex flex-wrap items-center gap-1.5 text-sm">
          {plan && (
            <span
              className={`rounded-full border px-2 py-0.5 font-semibold ${
                statusTone[plan.solver_status] || statusTone.UNKNOWN
              }`}
            >
              {plan.solver_status}
            </span>
          )}
          {plan?.validated && (
            <span className="rounded-full border border-[#a6c1ae] bg-[#e3eee6] px-2 py-0.5 text-[#103e33]">
              Validated
            </span>
          )}
          {isApproved && (
            <span className="rounded-full border border-[#a6c1ae] bg-[#e3eee6] px-2 py-0.5 text-[#103e33]">
              Approved
            </span>
          )}
          {isStale && (
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[#913412]">
              Stale (input v{inputVersion})
            </span>
          )}
        </div>
      </div>

      {activeJob && ['QUEUED', 'RUNNING'].includes(activeJob.status) && (
        <div className="mb-3 rounded-lg border border-[#a6c1ae] bg-[#e3eee6] px-3 py-2 text-sm text-[#103e33]">
          Solver job <span className="font-mono">{activeJob.job_id}</span> ({activeJob.mode}) is{' '}
          <span className="font-semibold">{activeJob.status}</span>...
        </div>
      )}

      {!plan ? (
        <p className="text-sm text-[#4c6059]">
          No validated plan published yet. Click <span className="text-[#913412]">Optimize</span> to
          seat confirmed guests.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-2.5 text-sm">
          <div className="rounded-lg border border-[#dde3db] bg-white p-2.5">
            <div className="text-[#4c6059]">Guests seated</div>
            <div className="mt-0.5 text-lg font-semibold text-[#103e33]">
              {m.assigned_guests ?? 0}
              <span className="ml-1 text-sm font-normal text-[#4c6059]">
                / {m.usable_capacity ?? 0} cap
              </span>
            </div>
          </div>
          <div className="rounded-lg border border-[#dde3db] bg-white p-2.5">
            <div className="text-[#4c6059]">Draught preferences missed</div>
            <div className="mt-0.5 text-lg font-semibold text-[#913412]">
              {m.unmet_avoid_draught ?? 0}
            </div>
          </div>
          <div className="rounded-lg border border-[#dde3db] bg-white p-2.5">
            <div className="text-[#4c6059]">Family Splits</div>
            <div className="mt-0.5 text-lg font-semibold text-[#103e33]">
              {m.family_splits ?? 0}
            </div>
          </div>
          <div className="rounded-lg border border-[#dde3db] bg-white p-2.5">
            <div className="text-[#4c6059]">Friend Pairs Seated</div>
            <div className="mt-0.5 text-lg font-semibold text-[#103e33]">
              {m.friend_pairs_satisfied ?? 0}
              <span className="ml-1 text-sm font-normal text-[#4c6059]">
                / {m.friend_pairs_total ?? 0}
              </span>
            </div>
          </div>
          <div className="rounded-lg border border-[#dde3db] bg-white p-2.5">
            <div className="text-[#4c6059]">Guests moved</div>
            <div className="mt-0.5 text-lg font-semibold text-[#103e33]">
              {m.moved_guests ?? 0}
              <span className="ml-1 text-sm font-normal text-[#4c6059]">
                (cost {m.weighted_move_cost ?? 0})
              </span>
            </div>
          </div>
          <div className="rounded-lg border border-[#dde3db] bg-white p-2.5">
            <div className="text-[#4c6059]">Solve time</div>
            <div className="mt-0.5 text-lg font-semibold text-[#103e33]">
              {solver.elapsed_seconds !== undefined ? `${solver.elapsed_seconds}s` : '—'}
              <span className="ml-1 text-sm font-normal text-[#4c6059]">
                seed {solver.seed ?? '—'}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
