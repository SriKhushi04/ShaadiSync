import { useEffect, useState } from 'react';
import { getPlan } from '../api';

export default function Review({ event, plan }) {
  const approved = event.approved_plan_version;
  const baseline = plan.previous_plan_version ?? (approved !== plan.plan_version ? approved : null);
  const [before,setBefore] = useState(null);
  const [error,setError] = useState('');
  const [all,setAll] = useState(false);
  useEffect(() => {
    if (!baseline) return;
    const controller = new AbortController();
    getPlan(event.event_id, baseline, controller.signal).then(setBefore).catch(err=>{
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, [baseline, event.event_id]);
  if (error) return <p role="alert">{error}</p>;
  if (baseline && !before) return <p>Loading plan v{baseline}…</p>;
  const old = new Map(Object.entries(before?.assignments || {}));
  const current = new Map(Object.entries(plan.assignments));
  const rows = [...new Set([...old.keys(),...current.keys()])].sort().map(id=>{
    const from=old.get(id), to=current.get(id);
    const change = !baseline ? 'Assigned' : !from ? 'New' : !to ? 'Removed' : from === to ? 'Same' : 'Moved';
    return {id,from,to,change};
  });
  const changed = rows.filter(r=>r.change!=='Same');
  const count = type => changed.filter(r=>r.change===type).length;
  return <section className="panel">
    <h2>{baseline ? 'Changes from v'+baseline+' to v'+plan.plan_version : 'Assignments for v'+plan.plan_version}</h2>
    <p>{approved ? 'Approved plan v'+approved : 'Awaiting first approval'} · {plan.input_version===event.input_version ? 'Current input' : 'Based on older input v'+plan.input_version}</p>
    {baseline && <div className="tools">
      <strong>{count('Moved')} moved · {count('New')} new · {count('Removed')} removed</strong>
      {plan.previous_plan_version && <span>Weighted cost {plan.metrics.weighted_move_cost}</span>}
      <label><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/> Include unchanged guests</label>
    </div>}
    <div className="roster"><table><thead><tr><th>Guest</th><th>Before</th><th>After</th><th>Change</th></tr></thead>
      <tbody>{(all ? rows : changed).map(r=><tr key={r.id}><td>{r.id}</td><td>{r.from || '–'}</td><td>{r.to || '–'}</td><td>{r.change}</td></tr>)}</tbody>
    </table></div>
    {!changed.length && <p>No assignments changed.</p>}
    <details><summary>Solver details</summary>
      <p>{plan.validated && 'Independent validation passed. '} {plan.solver_status==='FEASIBLE' && 'Some preferences could still improve.'}</p>
      {plan.metrics.solver?.phases?.map(p=><p key={p.phase}>{p.phase.replaceAll('_',' ')} · {p.status} {p.value}</p>)}
    </details>
  </section>;
}
