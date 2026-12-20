import React from 'react';

export default function TableInspector({
  table,
  heaters,
  assignedGuests,
  movedGuestSet,
  newGuestIds,
  onUpdateTable,
  onClose,
}) {
  if (!table) {
    return (
      <div className="rounded-xl border border-[#dde3db] bg-white p-4 text-sm text-[#4c6059]">
        Select a table on the seating map to inspect guests or toggle table availability, heater
        assignment, and verified wheelchair routing.
      </div>
    );
  }

  function submit(e) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const changes = Object.fromEntries(form);
    for (const key of ['active','approved','draught_exposed','route_verified']) changes[key] = form.has(key);
    for (const key of ['capacity','wheelchair_slots','x','y']) changes[key] = Number(changes[key]);
    if (!changes.heater_id) changes.heater_id = null;
    if (changes.wheelchair_slots > changes.capacity) return window.alert('Wheelchair slots cannot exceed capacity.');
    if (table.active && !changes.active && !window.confirm('Deactivate '+table.table_id+' with '+assignedGuests.length+' assigned guests?')) return;
    onUpdateTable(table.table_id, changes);
  }
  return (
    <div className="panel inspector">
      <div className="tools"><h2>{table.table_id} / {assignedGuests.length} seated</h2><button onClick={onClose}>Close</button></div>
      <form key={JSON.stringify(table)} className="edit-grid" onSubmit={submit}>
        {Object.entries({active:'Active',approved:'Approved',route_verified:'Verified route',draught_exposed:'Draught exposed'}).map(([key,label])=>
          <label key={key}><input type="checkbox" name={key} defaultChecked={table[key]}/> {label}</label>)}
        <label>Zone<select name="zone" defaultValue={table.zone}>{['warm','normal','cold'].map(z=><option key={z}>{z}</option>)}</select></label>
        <label>Heater<select name="heater_id" defaultValue={table.heater_id || ''}><option value="">None</option>
          {heaters.map(h=><option key={h.heater_id} value={h.heater_id}>{h.heater_id} {h.working?'':'(failed)'}</option>)}</select></label>
        {Object.entries({capacity:'Capacity',wheelchair_slots:'Wheelchair slots',x:'Position X',y:'Position Y'}).map(([key,label])=>
          <label key={key}>{label}<input required name={key} type="number" min={key.length>1?0:undefined} step={key.length>1?1:'any'} defaultValue={table[key]}/></label>)}
        <button className="primary wide">Save table</button>
      </form>
      <div>
        <h3 className="mb-1.5 text-sm font-semibold uppercase tracking-wide text-[#4c6059]">
          Assigned Guests ({assignedGuests.length})
        </h3>
        {assignedGuests.length === 0 ? (
          <p className="text-sm text-[#4c6059]">No guests seated here in current plan.</p>
        ) : (
          <ul className="max-h-56 space-y-1.5 overflow-auto pr-1 text-sm">
            {assignedGuests.map((g) => (
              <li
                key={g.guest_id}
                className="flex flex-wrap items-center justify-between gap-1 rounded-md border border-[#dde3db]/80 bg-white px-2 py-1.5"
              >
                <div>
                  <span className="font-semibold text-[#103e33]">{g.guest_id}</span>
                  <span className="ml-1.5 text-[#4c6059]">{g.family_id}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                  {newGuestIds?.includes(g.guest_id) && <strong>New guest</strong>}
                  {movedGuestSet.has(g.guest_id) && (
                    <span className="rounded bg-[#e3eee6] px-1.5 py-0.5 text-xs text-[#103e33]">
                      moved
                    </span>
                  )}
                  {g.warmth_required && (
                    <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-xs text-[#913412]">
                      warm
                    </span>
                  )}
                  {g.wheelchair_required && (
                    <span className="rounded bg-[#e3eee6] px-1.5 py-0.5 text-xs text-[#103e33]">
                      wc
                    </span>
                  )}
                  {g.avoid_draught && (
                    <span className="rounded bg-[#e3eee6] px-1.5 py-0.5 text-xs text-[#103e33]">
                      no-draught
                    </span>
                  )}
                  {g.locked_table && (
                    <span className="rounded bg-[#e3eee6] px-1.5 py-0.5 text-xs text-[#103e33]">
                      locked
                    </span>
                  )}
                  <span className="rounded bg-[#edf1eb] px-1.5 py-0.5 text-xs text-[#4c6059]">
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
