import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  approvePlan,
  getEventInput,
  getJob,
  getLatestPlan,
  putEventInput,
  triggerOptimize,
  triggerRepair,
} from './api.js';
import MetricsBar from './components/MetricsBar.jsx';
import SeatingMap from './components/SeatingMap.jsx';
import TableInspector from './components/TableInspector.jsx';

const DEFAULT_EVENT_ID = 'demo-winter';

function parseGuestsCsv(csvText) {
  const lines = String(csvText || '')
    .replace(/\r\n/g, '\n')
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length < 2) return [];
  const headers = lines[0].split(',').map((h) => h.trim());
  const out = [];
  for (let i = 1; i < lines.length; i += 1) {
    const vals = lines[i].split(',').map((v) => v.trim());
    const row = {};
    headers.forEach((h, idx) => {
      row[h] = vals[idx] || '';
    });
    out.push({
      guest_id: row.guest_id,
      family_id: row.family_id,
      rsvp: row.rsvp,
      warmth_required: row.warmth_required.toLowerCase() === 'true',
      avoid_draught: row.avoid_draught.toLowerCase() === 'true',
      wheelchair_required: row.wheelchair_required.toLowerCase() === 'true',
      caregiver_id: row.caregiver_id,
      locked_table: row.locked_table,
      arrival_state: row.arrival_state,
    });
  }
  return out;
}

export default function App() {
  const [eventId] = useState(DEFAULT_EVENT_ID);
  const [eventData, setEventData] = useState(null);
  const [plan, setPlan] = useState(null);
  const [activeJob, setActiveJob] = useState(null);
  const [shortages, setShortages] = useState([]);
  const [banner, setBanner] = useState(null);
  const [selectedTableId, setSelectedTableId] = useState(null);
  const [showLateRsvp, setShowLateRsvp] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [lateGuest, setLateGuest] = useState({
    family_id: 'F999',
    warmth_required: true,
    avoid_draught: true,
    wheelchair_required: false,
    arrival_state: 'not_arrived',
  });
  const pollRef = useRef(null);

  const loadState = useCallback(async () => {
    try {
      const inp = await getEventInput(eventId);
      setEventData(inp);
      try {
        const latest = await getLatestPlan(eventId);
        setPlan(latest);
      } catch (err) {
        if (err.status !== 404) throw err;
        setPlan(null);
      }
    } catch (err) {
      setBanner({ type: 'error', text: `Could not load event "${eventId}": ${err.message}` });
    }
  }, [eventId]);

  useEffect(() => {
    loadState();
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [loadState]);

  const pollJob = useCallback(
    (jobId) => {
      if (pollRef.current) clearInterval(pollRef.current);
      pollRef.current = setInterval(async () => {
        try {
          const job = await getJob(jobId);
          setActiveJob(job);
          if (job.status === 'COMPLETED' || job.status === 'FAILED') {
            clearInterval(pollRef.current);
            pollRef.current = null;
            setShortages(job.shortages || []);
            if (job.status === 'COMPLETED' && job.validated) {
              setBanner({
                type: 'success',
                text: `${job.mode === 'repair' ? 'Repair' : 'Optimization'} completed (${job.solver_status}, plan v${job.plan_version}, validated).`,
              });
              await loadState();
            } else {
              const firstMsg =
                job.shortages?.[0]?.message ||
                job.validation_errors?.[0] ||
                job.error ||
                `Solver finished with status ${job.solver_status}`;
              setBanner({ type: 'error', text: firstMsg });
            }
          }
        } catch (err) {
          clearInterval(pollRef.current);
          pollRef.current = null;
          setBanner({ type: 'error', text: `Job polling failed: ${err.message}` });
        }
      }, 600);
    },
    [loadState]
  );

  const pushInputUpdate = async (updatedFields, message) => {
    if (!eventData) return;
    setBanner(null);
    const payload = {
      guests_csv: updatedFields.guests_csv ?? eventData.guests_csv,
      venue: updatedFields.venue ?? eventData.venue,
      relationships: updatedFields.relationships ?? eventData.relationships,
    };
    try {
      const res = await putEventInput(eventId, payload);
      setEventData((prev) => ({
        ...prev,
        ...payload,
        input_version: res.input_version,
        guest_count: res.guest_count,
        confirmed_count: res.confirmed_count,
      }));
      setBanner({ type: 'info', text: `${message} (input v${res.input_version})` });
    } catch (err) {
      setBanner({ type: 'error', text: err.message });
    }
  };

  const handleToggleHeater = async (heaterId) => {
    if (!eventData) return;
    const nextHeaters = eventData.venue.heaters.map((h) =>
      h.heater_id === heaterId ? { ...h, working: !h.working } : h
    );
    const toggled = nextHeaters.find((h) => h.heater_id === heaterId);
    await pushInputUpdate(
      { venue: { ...eventData.venue, heaters: nextHeaters } },
      `Heater ${heaterId} marked ${toggled.working ? 'WORKING' : 'FAILED'}`
    );
  };

  const handleUpdateTable = async (tableId, patch) => {
    if (!eventData) return;
    const nextTables = eventData.venue.tables.map((t) =>
      t.table_id === tableId ? { ...t, ...patch } : t
    );
    await pushInputUpdate(
      { venue: { ...eventData.venue, tables: nextTables } },
      `Updated table ${tableId}`
    );
  };

  const handleAddLateRsvp = async (e) => {
    e.preventDefault();
    if (!eventData) return;
    const existing = parseGuestsCsv(eventData.guests_csv);
    const nextId = `G${String(existing.length + 1).padStart(4, '0')}`;
    const line = [
      nextId,
      lateGuest.family_id || 'F999',
      'confirmed',
      lateGuest.warmth_required ? 'true' : 'false',
      lateGuest.avoid_draught ? 'true' : 'false',
      lateGuest.wheelchair_required ? 'true' : 'false',
      '',
      '',
      lateGuest.arrival_state,
    ].join(',');
    const nextCsv = `${eventData.guests_csv.trim()}\n${line}`;
    setShowLateRsvp(false);
    await pushInputUpdate({ guests_csv: nextCsv }, `Added late RSVP ${nextId}`);
  };

  const handleUploadFiles = async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    const csvFile = form.guestsCsv.files?.[0];
    const venueFile = form.venueJson.files?.[0];
    const relFile = form.relationshipsJson.files?.[0];
    if (!csvFile || !venueFile) {
      setBanner({ type: 'error', text: 'Please select both guests.csv and venue.json.' });
      return;
    }
    try {
      const guestsCsv = await csvFile.text();
      const venue = JSON.parse(await venueFile.text());
      const relationships = relFile ? JSON.parse(await relFile.text()) : [];
      setShowUpload(false);
      await pushInputUpdate({ guests_csv: guestsCsv, venue, relationships }, 'Uploaded new event input');
      setPlan(null);
      setShortages([]);
    } catch (err) {
      setBanner({ type: 'error', text: `Upload parse failed: ${err.message}` });
    }
  };

  const handleOptimize = async () => {
    setBanner(null);
    setShortages([]);
    try {
      const job = await triggerOptimize(eventId, { time_limit_seconds: 20, seed: 42 });
      setActiveJob(job);
      pollJob(job.job_id);
    } catch (err) {
      setBanner({ type: 'error', text: err.message });
    }
  };

  const handleRepair = async () => {
    setBanner(null);
    setShortages([]);
    try {
      const job = await triggerRepair(eventId, { time_limit_seconds: 20, seed: 42 });
      setActiveJob(job);
      pollJob(job.job_id);
    } catch (err) {
      setBanner({ type: 'error', text: err.message });
    }
  };

  const handleApprove = async () => {
    if (!plan) return;
    setBanner(null);
    try {
      const res = await approvePlan(eventId, plan.plan_version);
      setEventData((prev) => ({ ...prev, approved_plan_version: res.plan_version }));
      setPlan((prev) => ({ ...prev, approved: true, approved_at: res.approved_at }));
      setBanner({ type: 'success', text: `Approved plan v${res.plan_version}.` });
    } catch (err) {
      setBanner({
        type: 'error',
        text: err.status === 409 ? `Cannot approve (409 stale): ${err.message}` : err.message,
      });
    }
  };

  const guests = useMemo(() => parseGuestsCsv(eventData?.guests_csv), [eventData?.guests_csv]);
  const guestsById = useMemo(() => new Map(guests.map((g) => [g.guest_id, g])), [guests]);
  const movedGuestIds = plan?.metrics?.moved_guest_ids || [];
  const movedGuestSet = useMemo(() => new Set(movedGuestIds), [movedGuestIds]);

  const selectedTable = useMemo(
    () => eventData?.venue?.tables?.find((t) => t.table_id === selectedTableId) || null,
    [eventData?.venue?.tables, selectedTableId]
  );

  const selectedGuests = useMemo(() => {
    if (!selectedTableId || !plan?.assignments) return [];
    const list = [];
    for (const [gid, tid] of Object.entries(plan.assignments)) {
      if (tid === selectedTableId) {
        const g = guestsById.get(gid);
        if (g) list.push(g);
      }
    }
    return list.sort((a, b) => a.guest_id.localeCompare(b.guest_id));
  }, [selectedTableId, plan?.assignments, guestsById]);

  const isSolving = activeJob && ['QUEUED', 'RUNNING'].includes(activeJob.status);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <h1 className="text-lg font-bold tracking-tight text-amber-300">
              ShaadiSync
              <span className="ml-2 text-xs font-normal text-slate-400">
                Winter Wedding Seating Optimiser
              </span>
            </h1>
            {eventData && (
              <p className="text-xs text-slate-400">
                Event <span className="font-mono text-slate-200">{eventData.event_id}</span> ·{' '}
                {eventData.confirmed_count} confirmed · {eventData.venue.tables.length} tables ·
                input v{eventData.input_version}
                {plan ? ` · plan v${plan.plan_version}` : ''}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowUpload(true)}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
            >
              Upload Input
            </button>
            <button
              type="button"
              onClick={() => setShowLateRsvp(true)}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
            >
              + Late RSVP
            </button>
            <button
              type="button"
              onClick={handleOptimize}
              disabled={isSolving || !eventData}
              className="rounded-lg bg-amber-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-50"
            >
              {isSolving && activeJob?.mode === 'optimize' ? 'Solving...' : 'Optimize'}
            </button>
            <button
              type="button"
              onClick={handleRepair}
              disabled={isSolving || !plan}
              className="rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              {isSolving && activeJob?.mode === 'repair' ? 'Repairing...' : 'Repair'}
            </button>
            <button
              type="button"
              onClick={handleApprove}
              disabled={!plan || isSolving}
              className="rounded-lg border border-sky-500/50 bg-sky-500/20 px-3.5 py-1.5 text-xs font-semibold text-sky-200 hover:bg-sky-500/30 disabled:opacity-50"
            >
              Approve Plan
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-4 px-4 py-4">
        {banner && (
          <div
            className={`rounded-lg border px-3.5 py-2 text-xs ${
              banner.type === 'error'
                ? 'border-red-500/40 bg-red-500/10 text-red-200'
                : banner.type === 'success'
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200'
                : 'border-indigo-500/40 bg-indigo-500/10 text-indigo-200'
            }`}
          >
            {banner.text}
          </div>
        )}

        {shortages.length > 0 && (
          <div className="rounded-xl border border-red-500/40 bg-red-950/40 p-3">
            <h2 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-red-300">
              Infeasible — Shortage Report
            </h2>
            <ul className="list-disc space-y-1 pl-5 text-xs text-red-100">
              {shortages.map((s, idx) => (
                <li key={`${s.category}-${idx}`}>{s.message}</li>
              ))}
            </ul>
          </div>
        )}

        {eventData?.venue?.heaters && (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/70 px-3.5 py-2.5">
            <span className="mr-1 text-xs font-semibold uppercase tracking-wide text-slate-400">
              Heaters (click to toggle failure):
            </span>
            {eventData.venue.heaters.map((h) => (
              <button
                key={h.heater_id}
                type="button"
                onClick={() => handleToggleHeater(h.heater_id)}
                className={`rounded-full border px-3 py-1 font-mono text-xs font-semibold transition ${
                  h.working
                    ? 'border-amber-500/50 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25'
                    : 'border-red-500/60 bg-red-500/20 text-red-200 line-through hover:bg-red-500/30'
                }`}
              >
                {h.heater_id}: {h.working ? 'OK' : 'FAILED'}
              </button>
            ))}
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            {eventData ? (
              <SeatingMap
                venue={eventData.venue}
                assignments={plan?.assignments}
                selectedTableId={selectedTableId}
                onSelectTable={setSelectedTableId}
                movedGuestIds={movedGuestIds}
              />
            ) : (
              <div className="flex h-96 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/70 text-sm text-slate-400">
                Loading venue...
              </div>
            )}
          </div>

          <div className="space-y-4">
            <MetricsBar
              plan={plan}
              inputVersion={eventData?.input_version}
              approvedPlanVersion={eventData?.approved_plan_version}
              activeJob={activeJob}
            />
            <TableInspector
              table={selectedTable}
              heaters={eventData?.venue?.heaters}
              assignedGuests={selectedGuests}
              movedGuestSet={movedGuestSet}
              onUpdateTable={handleUpdateTable}
            />
          </div>
        </div>
      </main>

      {showLateRsvp && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={handleAddLateRsvp}
            className="w-full max-w-sm space-y-3 rounded-xl border border-slate-700 bg-slate-900 p-5 text-xs"
          >
            <h2 className="text-sm font-bold text-slate-100">Add Synthetic Late RSVP</h2>
            <label className="block">
              <span className="text-slate-400">Family ID</span>
              <input
                value={lateGuest.family_id}
                onChange={(e) => setLateGuest((g) => ({ ...g, family_id: e.target.value }))}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </label>
            <div className="flex flex-wrap gap-3">
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={lateGuest.warmth_required}
                  onChange={(e) =>
                    setLateGuest((g) => ({ ...g, warmth_required: e.target.checked }))
                  }
                />
                Warmth required
              </label>
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={lateGuest.wheelchair_required}
                  onChange={(e) =>
                    setLateGuest((g) => ({ ...g, wheelchair_required: e.target.checked }))
                  }
                />
                Wheelchair required
              </label>
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={lateGuest.avoid_draught}
                  onChange={(e) =>
                    setLateGuest((g) => ({ ...g, avoid_draught: e.target.checked }))
                  }
                />
                Avoid draught
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowLateRsvp(false)}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-amber-500 px-3 py-1.5 font-semibold text-slate-950"
              >
                Add & Save
              </button>
            </div>
          </form>
        </div>
      )}

      {showUpload && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={handleUploadFiles}
            className="w-full max-w-md space-y-3 rounded-xl border border-slate-700 bg-slate-900 p-5 text-xs"
          >
            <h2 className="text-sm font-bold text-slate-100">Upload Event Files</h2>
            <label className="block">
              <span className="text-slate-400">guests.csv (required)</span>
              <input name="guestsCsv" type="file" accept=".csv" className="mt-1 block w-full text-slate-300" />
            </label>
            <label className="block">
              <span className="text-slate-400">venue.json (required)</span>
              <input name="venueJson" type="file" accept=".json" className="mt-1 block w-full text-slate-300" />
            </label>
            <label className="block">
              <span className="text-slate-400">relationships.json (optional)</span>
              <input name="relationshipsJson" type="file" accept=".json" className="mt-1 block w-full text-slate-300" />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowUpload(false)}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-amber-500 px-3 py-1.5 font-semibold text-slate-950"
              >
                Upload
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
