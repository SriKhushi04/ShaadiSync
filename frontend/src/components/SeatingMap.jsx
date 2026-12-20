import React, { useMemo } from 'react';

function zoneColors(table, heaterMap) {
  const usable = table.active && table.approved && table.capacity > 0;
  const heater = table.heater_id ? heaterMap.get(table.heater_id) : null;
  const failed = heater && !heater.working;
  const stroke = usable ? '#17473c' : '#737874';
  const fill = !usable ? '#e2e1dc' : failed ? '#ffd4bf' : table.zone === 'warm' ? '#ffe1ce'
    : table.zone === 'cold' ? '#ffffff' : '#d6e6dc';
  return { fill, stroke: failed ? '#ad3513' : stroke, text: '#123e34', dashed: !usable || failed };
}

function tableLabel(t, used, heaters) {
  const state = !t.active || !t.approved ? 'unavailable' : t.zone;
  const heater = heaters.get(t.heater_id);
  return [t.table_id, state, used + ' of ' + t.capacity + ' seated',
    t.draught_exposed && 'draught exposed', heater && !heater.working && 'heater failed',
    t.route_verified && t.wheelchair_slots && t.wheelchair_slots + ' wheelchair slots'].filter(Boolean).join(', ');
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
    <div className="rounded-xl border border-[#dde3db] bg-white p-3">
      <div className="map-heading">
        <h2>Venue layout</h2>
        <input type="search" list="venue-tables" aria-label="Search tables" placeholder="Find table ID"
          onChange={e=>{const t=tables.find(item=>item.table_id.toLowerCase()===e.target.value.trim().toLowerCase());if(t) onSelectTable(t.table_id);}}/>
        <datalist id="venue-tables">{tables.map(t=><option key={t.table_id} value={t.table_id}/>)}</datalist>
        <select aria-label="Inspect a table" value={selectedTableId || ''} onChange={e => onSelectTable(e.target.value)}>
          <option value="">Inspect a table</option>
          {tables.map(t => <option key={t.table_id} value={t.table_id}>{t.table_id} / {t.zone}</option>)}
        </select>
      </div>
      <div className="key">
        <span>Warm</span><span>Normal</span><span>Cold</span><span>Unavailable</span>
        <span>W: wheelchair slots</span><span>D: draught</span><span>+: moved</span>
      </div>
      <div className="overflow-auto rounded-lg border border-[#dde3db]/80 bg-white">
        <svg
          viewBox={viewBox}
          className="min-w-[730px] w-full select-none"
          role="group"
          aria-label={`Seating map for venue ${venue?.venue_id || ''}`}
        >
          {tables.map((t) => {
            const c = zoneColors(t, heaterMap);
            const used = occupancyByTable.get(t.table_id) || 0;
            const movedCount = movedCountByTable.get(t.table_id) || 0;
            const isSelected = selectedTableId === t.table_id;
            const r = 40;
            const hasVerifiedWc = t.route_verified && t.wheelchair_slots > 0 && t.active && t.approved;

            return (
              <g
                key={t.table_id}
                id={`table-${t.table_id}`}
                data-table-id={t.table_id}
                transform={`translate(${t.x}, ${t.y})`}
                role="button"
                tabIndex={0}
                aria-label={tableLabel(t, used, heaterMap)}
                aria-pressed={isSelected}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelectTable(t.table_id);
                  }
                }}
                className="table-target"
                onClick={() => onSelectTable(t.table_id)}
              >
                {isSelected && (
                  <circle
                    r={r + 8}
                    fill="none"
                    stroke="#b63e17"
                    strokeWidth="2.5"
                    strokeOpacity="0.9"
                  />
                )}
                {movedCount > 0 && (
                  <circle
                    r={r + 4}
                    fill="none"
                    stroke="#b63e17"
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
                  fontSize="16"
                  fontWeight="700"
                  fontFamily="ui-monospace, SFMono-Regular, monospace"
                >
                  {t.table_id}
                </text>
                <text
                  y="9"
                  textAnchor="middle"
                  fill={c.text}
                  fontSize="14"
                  opacity="0.92"
                >
                  {used}/{t.capacity}
                </text>
                {t.draught_exposed && <text x="33" y="37" fontSize="16" fill="#8a2b0b" fontWeight="bold">D</text>}
                {t.heater_id && (
                  <text
                    y="22"
                    textAnchor="middle"
                    fill={c.text}
                    fontSize="11"
                    opacity="0.75"
                  >
                    {heaterMap.get(t.heater_id)?.working === false ? 'OFF' : t.heater_id}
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
                    <circle r="9" fill="#ad3513" stroke="#b63e17" strokeWidth="1" />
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
