import React, { useMemo } from 'react';

function zoneColors(table, heaterMap) {
  const usable = table.active && table.approved && table.capacity > 0;
  const heater = table.heater_id ? heaterMap.get(table.heater_id) : null;
  const heaterWorking = Boolean(heater && heater.working);

  if (!usable) {
    return { fill: '#1e293b', stroke: '#64748b', text: '#94a3b8', dashed: true };
  }
  if (table.zone === 'warm' && heaterWorking) {
    return { fill: '#78350f', stroke: '#f59e0b', text: '#fef3c7', dashed: false };
  }
  if (table.zone === 'warm' && !heaterWorking) {
    return { fill: '#7f1d1d', stroke: '#f87171', text: '#fee2e2', dashed: true };
  }
  if (table.zone === 'cold') {
    return { fill: '#0c4a6e', stroke: '#38bdf8', text: '#e0f2fe', dashed: false };
  }
  if (heater && !heater.working) {
    return { fill: '#451a03', stroke: '#fb923c', text: '#ffedd5', dashed: true };
  }
  return { fill: '#1e1b4b', stroke: '#818cf8', text: '#e0e7ff', dashed: false };
}

export default function SeatingMap({
  venue,
  assignments,
  selectedTableId,
  onSelectTable,
  movedGuestIds,
}) {
  const { viewBox, heaterMap, occupancyByTable, movedCountByTable } = useMemo(() => {
    const tables = venue?.tables || [];
    const hMap = new Map((venue?.heaters || []).map((h) => [h.heater_id, h]));

    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const t of tables) {
      minX = Math.min(minX, t.x);
      minY = Math.min(minY, t.y);
      maxX = Math.max(maxX, t.x);
      maxY = Math.max(maxY, t.y);
    }
    if (!Number.isFinite(minX)) {
      minX = 0;
      minY = 0;
      maxX = 800;
      maxY = 500;
    }
    const pad = 72;
    const vb = `${minX - pad} ${minY - pad} ${Math.max(200, maxX - minX + pad * 2)} ${Math.max(180, maxY - minY + pad * 2)}`;

    const occ = new Map();
    const moved = new Map();
    const movedSet = new Set(movedGuestIds || []);
    if (assignments) {
      for (const [gid, tid] of Object.entries(assignments)) {
        occ.set(tid, (occ.get(tid) || 0) + 1);
        if (movedSet.has(gid)) {
          moved.set(tid, (moved.get(tid) || 0) + 1);
        }
      }
    }

    return {
      viewBox: vb,
      heaterMap: hMap,
      occupancyByTable: occ,
      movedCountByTable: moved,
    };
  }, [venue, assignments, movedGuestIds]);

  const tables = venue?.tables || [];

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-amber-500" />
            Warm (heater OK)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full border border-dashed border-red-400 bg-red-900" />
            Heater failed
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-indigo-400" />
            Normal
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
            Cold / Draughty
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
            Moved in repair
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-slate-600" />
            Inactive / Unapproved
          </span>
        </div>
        <span className="font-mono text-slate-500">venue: {venue?.venue_id}</span>
      </div>

      <div className="overflow-auto rounded-lg border border-slate-800/80 bg-slate-950/80">
        <svg
          viewBox={viewBox}
          className="h-[480px] w-full select-none"
          role="img"
          aria-label={`Seating map for venue ${venue?.venue_id || ''}`}
        >
          {tables.map((t) => {
            const c = zoneColors(t, heaterMap);
            const used = occupancyByTable.get(t.table_id) || 0;
            const movedCount = movedCountByTable.get(t.table_id) || 0;
            const isSelected = selectedTableId === t.table_id;
            const r = 34;
            const hasVerifiedWc = t.route_verified && t.wheelchair_slots > 0 && t.active && t.approved;

            return (
              <g
                key={t.table_id}
                id={`table-${t.table_id}`}
                data-table-id={t.table_id}
                transform={`translate(${t.x}, ${t.y})`}
                className="cursor-pointer transition-opacity hover:opacity-95"
                onClick={() => onSelectTable(t.table_id)}
              >
                {isSelected && (
                  <circle
                    r={r + 8}
                    fill="none"
                    stroke="#f8fafc"
                    strokeWidth="2.5"
                    strokeOpacity="0.9"
                  />
                )}
                {movedCount > 0 && (
                  <circle
                    r={r + 4}
                    fill="none"
                    stroke="#34d399"
                    strokeWidth="2"
                  />
                )}
                <circle
                  r={r}
                  fill={c.fill}
                  stroke={c.stroke}
                  strokeWidth={isSelected ? '3' : '2'}
                  strokeDasharray={c.dashed ? '5 3' : undefined}
                />
                <text
                  y="-7"
                  textAnchor="middle"
                  fill={c.text}
                  fontSize="12"
                  fontWeight="700"
                  fontFamily="ui-monospace, SFMono-Regular, monospace"
                >
                  {t.table_id}
                </text>
                <text
                  y="9"
                  textAnchor="middle"
                  fill={c.text}
                  fontSize="11"
                  opacity="0.92"
                >
                  {used}/{t.capacity}
                </text>
                {t.heater_id && (
                  <text
                    y="22"
                    textAnchor="middle"
                    fill={c.text}
                    fontSize="8.5"
                    opacity="0.75"
                  >
                    {t.heater_id}
                  </text>
                )}
                {hasVerifiedWc && (
                  <g transform={`translate(${r - 8}, ${-r + 8})`}>
                    <circle r="10" fill="#0f766e" stroke="#5eead4" strokeWidth="1" />
                    <text
                      y="3.5"
                      textAnchor="middle"
                      fill="#ecfeff"
                      fontSize="9"
                      fontWeight="700"
                    >
                      W{t.wheelchair_slots}
                    </text>
                  </g>
                )}
                {!t.route_verified && t.wheelchair_slots > 0 && (
                  <g transform={`translate(${r - 8}, ${-r + 8})`}>
                    <circle r="10" fill="#3f3f46" stroke="#a1a1aa" strokeWidth="1" strokeDasharray="2 2" />
                    <text y="3.5" textAnchor="middle" fill="#e4e4e7" fontSize="8">
                      ?
                    </text>
                  </g>
                )}
                {movedCount > 0 && (
                  <g transform={`translate(${-r + 6}, ${-r + 8})`}>
                    <circle r="9" fill="#065f46" stroke="#34d399" strokeWidth="1" />
                    <text y="3" textAnchor="middle" fill="#d1fae5" fontSize="9" fontWeight="700">
                      +{movedCount}
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}
