import React from 'react';

export default function TableInspector({
  table,
  heaters,
  assignedGuests,
  movedGuestSet,
  onUpdateTable,
}) {
  if (!table) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 text-sm text-slate-400">
        Select a table on the seating map to inspect guests or toggle table availability, heater
        assignment, and verified wheelchair routing.
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <h2 className="font-mono text-base font-bold text-slate-100">{table.table_id}</h2>
          <p className="text-xs text-slate-400">
            {assignedGuests.length}/{table.capacity} seated · zone: {table.zone}
          </p>
        </div>
        <span className="rounded-md bg-slate-800 px-2 py-1 text-xs text-slate-300">
          {table.heater_id || 'no heater'}
        </span>
      </div>

      <div className="mb-3 grid grid-cols-2 gap-2 text-xs">
        <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-2">
          <input
            type="checkbox"
            checked={Boolean(table.active)}
            onChange={(e) => onUpdateTable(table.table_id, { active: e.target.checked })}
            className="accent-amber-500"
          />
          Active
        </label>
        <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-2">
          <input
            type="checkbox"
            checked={Boolean(table.approved)}
            onChange={(e) => onUpdateTable(table.table_id, { approved: e.target.checked })}
            className="accent-amber-500"
          />
          Approved
        </label>
        <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-2">
          <input
            type="checkbox"
            checked={Boolean(table.route_verified)}
            onChange={(e) => onUpdateTable(table.table_id, { route_verified: e.target.checked })}
            className="accent-teal-400"
          />
          WC route verified
        </label>
        <label className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-1.5">
          <span className="text-slate-400">Zone</span>
          <select
            value={table.zone}
            onChange={(e) => onUpdateTable(table.table_id, { zone: e.target.value })}
            className="rounded bg-slate-900 px-1.5 py-0.5 text-slate-100"
          >
            <option value="warm">warm</option>
            <option value="normal">normal</option>
            <option value="cold">cold</option>
          </select>
        </label>
        <label className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-1.5">
          <span className="text-slate-400">Capacity</span>
          <input
            type="number"
            min={0}
            value={table.capacity}
            onChange={(e) =>
              onUpdateTable(table.table_id, { capacity: Math.max(0, Number(e.target.value) || 0) })
            }
            className="w-14 rounded bg-slate-900 px-1.5 py-0.5 text-right text-slate-100"
          />
        </label>
        <label className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-1.5">
          <span className="text-slate-400">WC slots</span>
          <input
            type="number"
            min={0}
            value={table.wheelchair_slots}
            onChange={(e) =>
              onUpdateTable(table.table_id, {
                wheelchair_slots: Math.max(0, Number(e.target.value) || 0),
              })
            }
            className="w-14 rounded bg-slate-900 px-1.5 py-0.5 text-right text-slate-100"
          />
        </label>
        <label className="col-span-2 flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-1.5">
          <span className="text-slate-400">Heater</span>
          <select
            value={table.heater_id || ''}
            onChange={(e) =>
              onUpdateTable(table.table_id, { heater_id: e.target.value || null })
            }
            className="rounded bg-slate-900 px-2 py-0.5 text-slate-100"
          >
            <option value="">None</option>
            {(heaters || []).map((h) => (
              <option key={h.heater_id} value={h.heater_id}>
                {h.heater_id} ({h.working ? 'working' : 'failed'})
              </option>
            ))}
          </select>
        </label>
      </div>

      <div>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">
          Assigned Guests ({assignedGuests.length})
        </h3>
        {assignedGuests.length === 0 ? (
          <p className="text-xs text-slate-500">No guests seated here in current plan.</p>
        ) : (
          <ul className="max-h-56 space-y-1.5 overflow-auto pr-1 text-xs">
            {assignedGuests.map((g) => (
              <li
                key={g.guest_id}
                className="flex flex-wrap items-center justify-between gap-1 rounded-md border border-slate-800/80 bg-slate-950/60 px-2 py-1.5"
              >
                <div>
                  <span className="font-mono font-semibold text-slate-100">{g.guest_id}</span>
                  <span className="ml-1.5 text-slate-400">{g.family_id}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                  {movedGuestSet.has(g.guest_id) && (
                    <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] text-emerald-300">
                      moved
                    </span>
                  )}
                  {g.warmth_required && (
                    <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                      warm
                    </span>
                  )}
                  {g.wheelchair_required && (
                    <span className="rounded bg-teal-500/20 px-1.5 py-0.5 text-[10px] text-teal-300">
                      wc
                    </span>
                  )}
                  {g.avoid_draught && (
                    <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-[10px] text-sky-300">
                      no-draught
                    </span>
                  )}
                  {g.locked_table && (
                    <span className="rounded bg-purple-500/20 px-1.5 py-0.5 text-[10px] text-purple-300">
                      locked
                    </span>
                  )}
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                    {g.arrival_state}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
