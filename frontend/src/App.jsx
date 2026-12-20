import { Brand } from './Landing.jsx';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  approvePlan,
  getEventInput,
  getJob,
  getLatestPlan,
  putEventInput,
  resetEvent,
  triggerOptimize,
  triggerRepair,
} from './api.js';
import MetricsBar from './components/MetricsBar.jsx';
import SeatingMap from './components/SeatingMap.jsx';
import TableInspector from './components/TableInspector.jsx';

import GuestList, { GuestForm } from './components/GuestList';
import { Editor, ImportForm } from './components/Editor';
import Review from './components/Review';

export default function App() {
  const eventId = new URLSearchParams(location.search).get('event') || 'demo-winter';
  const [view,setView] = useState('Venue');
  const [editing,setEditing] = useState(null);
  const [saving,setSaving] = useState(false);
  const [eventData, setEventData] = useState(null);
  const [plan, setPlan] = useState(null);
  const [activeJob, setActiveJob] = useState(null);
  const [shortages, setShortages] = useState([]);
  const [banner, setBanner] = useState(null);
  const [selectedTableId, setSelectedTableId] = useState(null);
  const [showLateRsvp, setShowLateRsvp] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [showResetConfirm, setShowResetConfirm] = useState(false);
  const loadState = useCallback(async (signal) => {
    const inp = await getEventInput(eventId, signal);
    const latest = inp.latest_plan_version ? await getLatestPlan(eventId, signal) : null;
    if (signal?.aborted) return;
    setEventData((prev) => prev?.input_version > inp.input_version ? prev : inp);
    setPlan(latest);
    return latest;
  }, [eventId]);

  useEffect(() => {
    const controller = new AbortController();
    loadState(controller.signal).catch((err) => {
      if (!controller.signal.aborted) setBanner({ type: 'error', text: err.message, reload: true });
    });
    return () => controller.abort();
  }, [loadState]);

  const isSolving = ['QUEUED', 'RUNNING'].includes(activeJob?.status);
  const jobId = isSolving ? activeJob.job_id : null;
  useEffect(() => {
    if (!jobId) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer;
    let failures = 0;
    async function poll() {
      try {
        const job = await getJob(jobId, signal);
        if (signal.aborted) return;
        if (['QUEUED', 'RUNNING'].includes(job.status)) {
          failures = 0;
          setActiveJob(job);
          timer = setTimeout(poll, 600);
          return;
        }
        if (job.status === 'COMPLETED' || job.status === 'SUPERSEDED') {
          const latest = await loadState(signal);
          if (signal.aborted) return;
          if (job.status === 'SUPERSEDED' || latest?.plan_version !== job.plan_version) {
            setBanner({ type: 'info', text: 'The event changed during this solve. Showing the current event.' });
          } else {
            setBanner({ type: 'success', text: `Plan v${job.plan_version} validated (${job.solver_status}).` });
          }
          setShortages([]);
        } else {
          setShortages(job.shortages || []);
          const reason = job.validation_errors?.[0] || job.error;
          const explanation = {
            INFEASIBLE: 'No valid seating plan exists for these inputs.',
            UNKNOWN: 'The solver could not confirm a plan in time. Try again.',
            MODEL_INVALID: 'Check your inputs. ' + (reason || 'The solver rejected this plan.'),
          };
          setBanner({ type: 'error', text: explanation[job.solver_status] || reason || 'Solve failed. Try again.' });
        }
        setActiveJob(job);
      } catch (err) {
        if (signal.aborted) return;
        if (err.status !== 404 && ++failures <= 3) {
          timer = setTimeout(poll, 600 * 2 ** (failures - 1));
          return;
        }
        setActiveJob((prev) => ({ ...prev, status: 'PAUSED' }));
        setBanner({ type: 'error', text: `Could not check the job. ${err.message}`, reload: err.status === 404 });
      }
    }
    poll();
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [jobId, loadState]);

  const pushInputUpdate = async (updatedFields, message) => {
    setBanner(null);
    const payload = {
      expected_input_version: eventData?.input_version ?? 0,
      guests_csv: updatedFields.guests_csv ?? eventData?.guests_csv,
      venue: updatedFields.venue ?? eventData?.venue,
      relationships: updatedFields.relationships ?? eventData?.relationships,
    };
    try {
      setSaving(true);
      const res = await putEventInput(eventId, payload);
      setShortages([]);
      setEventData((prev) => prev?.input_version > res.input_version ? prev : { ...prev, ...res });
      setBanner({ type: 'info', text: `${message} (input v${res.input_version})` });
      return true;
    } catch (err) {
      setBanner({ type: 'error', text: err.message, reload: err.status === 409 });
      return false;
    } finally {
      setSaving(false);
    }
  };

  const handleToggleHeater = async (heaterId) => {
    if (!eventData) return;
    const affected = eventData.venue.tables.filter(t=>t.heater_id === heaterId);
    if (!window.confirm('Switch '+heaterId+' for '+affected.length+' tables? This changes the input version.')) return;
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

  const addTable = async () => {
    const { venue } = eventData;
    const ids = new Set(venue.tables.map(t => t.table_id));
    let number = venue.tables.length + 1;
    while (ids.has('T'+number)) number++;
    const table = {
      table_id:'T'+number, x:90, y:venue.tables.reduce((y,t)=>Math.max(y,t.y),0)+125,
      zone:'normal', capacity:10, wheelchair_slots:0, route_verified:false,
      draught_exposed:false, active:true, approved:false, heater_id:null,
    };
    if (await pushInputUpdate({venue:{...venue,tables:[...venue.tables,table]}}, 'Added unapproved table')) {
      setSelectedTableId(table.table_id);
    }
  };

  const importEvent = async (payload) => {
    const id = 'wedding-' + crypto.randomUUID();
    await putEventInput(id, { ...payload, expected_input_version: 0 });
    location.assign('?event='+id+'#planner');
  };

  const approvedVersion = eventData?.approved_plan_version;
  const baselineVersion = approvedVersion ?? plan?.plan_version;
  const startSolve = async (mode) => {
    setBanner(null);
    setShortages([]);
    setView('Venue');
    setActiveJob({ mode, status: 'QUEUED' });
    try {
      const options = { time_limit_seconds: 20, seed: 42, expected_input_version: eventData.input_version };
      const job = mode === 'repair'
        ? await triggerRepair(eventId, { ...options, expected_baseline_version: baselineVersion })
        : await triggerOptimize(eventId, options);
      setActiveJob(job);
    } catch (err) {
      setActiveJob(null);
      setBanner({ type: 'error', text: err.message, reload: err.status === 409 });
    }
  };

  const handleApprove = async () => {
    if (!plan) return;
    if (!window.confirm('Approve plan v'+plan.plan_version+' for '+eventData.confirmed_count+' confirmed guests?')) return;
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

  const handleResetDemo = async () => {
    setBanner(null);
    try {
      setSaving(true);
      const res = await resetEvent(eventId);
      setShowResetConfirm(false);
      setActiveJob(null);
      setPlan(null);
      setShortages([]);
      setSelectedTableId(null);
      setEditing(null);
      setView('Venue');
      setEventData(res);
      setBanner({
        type: 'success',
        text: `Reset "${eventId}" to the original ${res.confirmed_count} confirmed guests and ${res.venue.tables.length} tables (input v${res.input_version}). Previous seating results were cleared.`,
      });
    } catch (err) {
      setBanner({ type: 'error', text: `Reset failed: ${err.message}` });
    } finally {
      setSaving(false);
    }
  };

  const guests = eventData?.guests ?? [];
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


  return (
    <div className="planner min-h-screen">
      <header>
        <div className="mx-auto max-w-7xl px-4 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Brand/>
            <a className="underline underline-offset-4" href="#home">Back to home</a>
          </div>
          <div className="workspace-heading">
            <h1>Seating planner</h1>
            {eventData && <p>{eventData.confirmed_count} confirmed guests / {eventData.venue.tables.length} tables / Input v{eventData.input_version}{plan && ' / Plan v' + plan.plan_version}</p>}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowUpload(true)}
              className="rounded-lg border border-[#c3cec4] bg-[#edf1eb] px-3 py-1.5 text-sm font-medium text-[#17473c] hover:bg-[#dbe9dc]"
            >
              Upload input
            </button>
            <button
              type="button"
              disabled={!eventData || saving} onClick={() => { setEditing(null); setShowLateRsvp(true); }}
              className="rounded-lg border border-[#c3cec4] bg-[#edf1eb] px-3 py-1.5 text-sm font-medium text-[#17473c] hover:bg-[#dbe9dc]"
            >
              + Late RSVP
            </button>
            <button
              type="button"
              onClick={() => startSolve('optimize')}
              disabled={saving || isSolving || !eventData}
              className="rounded-lg bg-[#103e33] px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-[#205a48] disabled:opacity-50"
            >
              {isSolving && activeJob?.mode === 'optimize' ? 'Solving...' : 'Optimize'}
            </button>
            <button
              type="button"
              onClick={() => startSolve('repair')}
              disabled={saving || isSolving || !plan}
              className="rounded-lg bg-[#17473c] px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-[#205a48] disabled:opacity-50"
            >
              {isSolving && activeJob?.mode === 'repair' ? 'Repairing...' :
                plan ? `Repair from ${approvedVersion ? 'approved plan' : 'draft'} v${baselineVersion}` : 'Repair'}
            </button>
            <button
              type="button"
              onClick={handleApprove}
              disabled={!plan || saving || approvedVersion === plan.plan_version || isSolving || plan.input_version !== eventData?.input_version}
              className="rounded-lg border border-[#a6c1ae] bg-[#e3eee6] px-3.5 py-1.5 text-sm font-semibold text-[#103e33] hover:bg-[#e3eee6] disabled:opacity-50"
            >
              Approve plan
            </button>
            <button
              type="button"
              onClick={() => setShowResetConfirm(true)}
              disabled={saving || isSolving || !eventData}
              className="rounded-lg border border-red-500/40 bg-[#ffe7da] px-3 py-1.5 text-sm font-semibold text-[#913412] hover:bg-[#ffd4bf] disabled:opacity-50"
            >
              Reset Demo Data
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-4 px-4 py-4">
        {banner && (
          <div
            className={`rounded-lg border px-3.5 py-2 text-sm ${
              banner.type === 'error'
                ? 'border-red-500/40 bg-red-500/10 text-[#913412]'
                : banner.type === 'success'
                ? 'border-[#a6c1ae] bg-[#e3eee6] text-[#103e33]'
                : 'border-[#a6c1ae] bg-[#e3eee6] text-[#103e33]'
            }`}
          >
            <span role="status">{banner.text}</span>
            {banner.reload && (
              <button type="button" className="ml-3 underline" onClick={() => window.location.reload()}>
                Reload event
              </button>
            )}
          </div>
        )}

        {activeJob?.status === 'PAUSED' && (
          <button type="button" className="mb-3 underline" onClick={() => {
            setBanner(null);
            setActiveJob({ ...activeJob, status: 'RUNNING' });
          }}>Resume job tracking</button>
        )}

        {shortages.length > 0 && (
          <div className="rounded-xl border border-red-500/40 bg-[#ffe7da] p-3">
            <h2 className="mb-1.5 text-sm font-semibold uppercase tracking-wide text-[#913412]">
              Infeasible — Shortage Report
            </h2>
            <ul className="list-disc space-y-1 pl-5 text-sm text-[#913412]">
              {shortages.map((s, idx) => (
                <li key={`${s.category}-${idx}`}>{s.message} {s.short_by > 0 && <strong>Required {s.required} / Available {s.available} / Short by {s.short_by}</strong>}</li>
              ))}
            </ul>
          </div>
        )}

        {!eventData && banner?.reload && <a href="?event=demo-winter#planner" className="underline">Return to the sample wedding</a>}
        {eventData && <nav className="workspace-tabs" aria-label="Planner views">
          {['Venue','Guests','Review'].map(name=><button key={name} aria-pressed={view===name}
            disabled={name==='Review' && !plan} onClick={()=>setView(name)}>{name}</button>)}
          {eventId!=='demo-winter' && <a href="?event=demo-winter#planner">Sample wedding</a>}
          <span>{eventData.venue.venue_id} / {approvedVersion ? 'Approved v'+approvedVersion : 'No approval yet'}
            {plan && approvedVersion!==plan.plan_version && ' / Draft v'+plan.plan_version}
            {plan && plan.input_version!==eventData.input_version && ' / Stale'}</span>
        </nav>}
        {view==='Guests' && eventData && <GuestList event={eventData} plan={plan} save={pushInputUpdate}
          edit={guest=>{setEditing(guest);setShowLateRsvp(true);}}/>}
        {view==='Review' && plan && <Review key={plan.plan_version + '/' + approvedVersion} event={eventData} plan={plan}/>}
        {view==='Venue' && <>
        {eventData?.venue?.heaters && (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[#dde3db] bg-white px-3.5 py-2.5">
            <span className="mr-1 text-sm font-semibold uppercase tracking-wide text-[#4c6059]">
              Heaters
            </span>
            <button className="primary" disabled={saving} onClick={addTable}>Add table</button>
            {eventData.venue.heaters.map((h) => (
              <button
                key={h.heater_id}
                type="button"
                onClick={() => handleToggleHeater(h.heater_id)}
                className={`rounded-full border px-3 py-1 text-sm font-semibold transition ${
                  h.working
                    ? 'border-amber-500/50 bg-amber-500/15 text-[#913412] hover:bg-amber-500/25'
                    : 'border-red-500/60 bg-red-500/20 text-[#913412] line-through hover:bg-red-500/30'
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
              <div className="flex h-96 items-center justify-center rounded-xl border border-[#dde3db] bg-white text-sm text-[#4c6059]">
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
            <TableInspector key={selectedTableId}
              onClose={()=>setSelectedTableId(null)}
              table={selectedTable}
              heaters={eventData?.venue?.heaters}
              assignedGuests={selectedGuests}
              newGuestIds={plan?.metrics?.newly_seated_guest_ids}
              movedGuestSet={movedGuestSet}
              onUpdateTable={handleUpdateTable}
            />
          </div>
        </div>
        </>}
      </main>
      {showLateRsvp && <Editor title={editing ? 'Edit '+editing.guest_id : 'Add a guest or family'} close={()=>setShowLateRsvp(false)}>
        <GuestForm guest={editing} event={eventData} save={async (updates,message)=>{
          const ok = await pushInputUpdate(updates,message);
          if (ok) setShowLateRsvp(false);
          return ok;
        }}/>
      </Editor>}
      {showUpload && <Editor title="Import a wedding" close={()=>setShowUpload(false)}>
        <ImportForm eventId={eventId} save={importEvent}/>
      </Editor>}
      {showResetConfirm && <Editor title="Reset demo data?" close={()=>setShowResetConfirm(false)}>
        <div className="space-y-4 text-sm text-[#4c6059]">
          <p>
            This will discard all current uploaded changes, guest or table edits, and existing seating
            or repair results for <strong className="text-[#103e33]">{eventId}</strong>, and restore
            the original <strong>400 confirmed guests</strong> across <strong>42 tables</strong> (10
            warm, 22 normal, 10 cold).
          </p>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowResetConfirm(false)}
              disabled={saving}
              className="rounded-lg border border-[#c3cec4] bg-[#edf1eb] px-3 py-1.5 text-sm font-medium text-[#17473c]"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleResetDemo}
              disabled={saving}
              className="rounded-lg bg-[#913412] px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-[#ad3513] disabled:opacity-50"
            >
              {saving ? 'Resetting...' : 'Confirm Reset'}
            </button>
          </div>
        </div>
      </Editor>}
    </div>
  );
}
