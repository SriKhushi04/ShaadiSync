import { useState } from 'react';

const needs = { warmth_required: 'Warmth', wheelchair_required: 'Wheelchair', avoid_draught: 'Avoid draught' };
const states = ['not_arrived', 'checked_in', 'seated', 'locked'];
const replies = ['confirmed', 'pending', 'cancelled'];

function csvFor(event, guests) {
  const header = event.guests_csv.split('\n', 1)[0];
  const fields = header.split(',');
  const rows = guests.map(g => fields.map(key => '"' + String(g[key] ?? '').replaceAll('"', '""') + '"').join(','));
  return [header, ...rows].join('\n');
}

export function GuestForm({ event, guest, save }) {
  const [count, setCount] = useState(1);
  const [error, setError] = useState('');
  async function submit(e) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const values = Object.fromEntries(form);
    delete values.quantity;
    for (const key of Object.keys(needs)) values[key] = form.has(key);
    if (!values.family_id.trim()) return setError('Enter a family ID.');
    let rows = [...event.guests];
    if (guest) {
      rows = rows.map(g => g.guest_id === guest.guest_id ? { ...g, ...values } : g);
    } else {
      const ids = new Set(rows.map(g => g.guest_id));
      let number = rows.length;
      for (let i = 0; i < Number(count); i++) {
        let id;
        do { id = 'G' + String(++number).padStart(4, '0'); } while (ids.has(id));
        rows.push({ ...values, guest_id: id });
      }
    }
    const result = await save({ guests_csv: csvFor(event, rows) }, guest ? 'Updated ' + guest.guest_id : 'Added ' + count + ' guest(s)');
    if (!result) setError('Check the guest details and caregiver ID. Reload if the event changed.');
  }
  return <form className="edit-grid" onSubmit={submit}>
    <label>Family ID<input name="family_id" required defaultValue={guest?.family_id || ''}/></label>
    {!guest && <label>Guests in family<input name="quantity" type="number" required min="1" max="400" value={count} onChange={e=>setCount(e.target.value)}/></label>}
    <label>RSVP<select name="rsvp" defaultValue={guest?.rsvp}>{replies.map(v=><option key={v}>{v}</option>)}</select></label>
    <label>Arrival<select name="arrival_state" defaultValue={guest?.arrival_state}>{states.map(v=><option key={v} value={v}>{v.replaceAll('_',' ')}</option>)}</select></label>
    <label>Locked table<select name="locked_table" defaultValue={guest?.locked_table || ''}><option value="">No lock</option>
      {event.venue.tables.map(t=><option key={t.table_id}>{t.table_id}</option>)}</select></label>
    <label>Caregiver ID<input name="caregiver_id" list="roster" defaultValue={guest?.caregiver_id}/></label>
    <datalist id="roster">{event.guests.map(g=><option key={g.guest_id} value={g.guest_id}/>)}</datalist>
    {count > 1 && <p className="wide">These settings apply to everyone added. Edit individual needs in Guests.</p>}
    {Object.entries(needs).map(([key,label])=><label key={key}><input type="checkbox" name={key} defaultChecked={guest?.[key]}/> {label}</label>)}
    {error && <p className="wide" role="alert">{error}</p>}
    <button className="primary wide">{guest ? 'Save guest' : 'Add guests'}</button>
  </form>;
}

export default function GuestList({ event, plan, edit, save }) {
  const [query,setQuery] = useState('');
  const [filter,setFilter] = useState('');
  const [family,setFamily] = useState('');
  const [status,setStatus] = useState('');
  const groups = [...new Set(event.guests.map(g=>g.family_id))].sort();
  const rows = event.guests.filter(g => (!family || g.family_id === family) &&
    (!status || g.rsvp === status) && (!filter || g[filter]) &&
    [g.guest_id,g.family_id,plan?.assignments[g.guest_id]].some(v=>v?.toLowerCase().includes(query.toLowerCase().trim())));
  const links = event.relationships;
  async function addPair(e) {
    e.preventDefault();
    const form = e.currentTarget;
    const pair = Object.fromEntries(new FormData(form));
    pair.weight = Number(pair.weight);
    pair.mandatory = pair.type !== 'friends';
    if (links.some(r => r.type === pair.type && ((pair.a === r.a && pair.b === r.b) || (pair.b === r.a && pair.a === r.b)))) {
      return window.alert('This relationship already exists.');
    }
    if (await save({relationships:[...links,pair]},'Relationship added')) form.reset();
  }
  return <section className="panel">
    <div className="tools">
      <input aria-label="Search guests" type="search" placeholder="Guest, family or table" value={query} onChange={e=>setQuery(e.target.value)}/>
      <select aria-label="Family" value={family} onChange={e=>setFamily(e.target.value)}><option value="">All families</option>{groups.map(f=><option key={f}>{f}</option>)}</select>
      <select aria-label="RSVP" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All RSVPs</option>{replies.map(v=><option key={v}>{v}</option>)}</select>
      <select aria-label="Needs" value={filter} onChange={e=>setFilter(e.target.value)}><option value="">All needs</option>{Object.entries({...needs,locked_table:'Locked table',caregiver_id:'Caregiver'}).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <strong>{rows.length} of {event.guests.length}</strong>
    </div>
    <details><summary>Relationships ({links.length})</summary>
      <form className="tools" onSubmit={addPair}>
        {['a','b'].map(key=><select key={key} required name={key} aria-label={'Guest '+key}><option value="">Guest {key.toUpperCase()}</option>{event.guests.map(g=><option key={g.guest_id}>{g.guest_id}</option>)}</select>)}
        <select name="type" aria-label="Relationship"><option>conflict</option><option>friends</option><option>caregiver</option></select>
        <label>Weight <input name="weight" type="number" min="1" max="1000" defaultValue="1" required/></label>
        <button className="primary">Add relationship</button>
      </form>
      <div className="pair-list">{links.map((r,i)=><div key={i}>{r.a} / {r.b} · {r.type} {r.type==='friends' && r.weight}
        <button onClick={()=>window.confirm('Remove '+r.type+' between '+r.a+' and '+r.b+'?') && save({relationships:links.filter((_,j)=>i!==j)},'Relationship removed')}>Remove</button></div>)}</div>
    </details>
    <div className="roster"><table><thead><tr>{['Guest','Family','RSVP','Arrival','Table','Needs & locks',''].map(h=><th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows.map(g=><tr key={g.guest_id}>
        <td>{g.guest_id}</td><td>{g.family_id}</td><td>{g.rsvp}</td><td>{g.arrival_state.replaceAll('_',' ')}</td>
        <td>{plan?.assignments[g.guest_id] || '–'}</td>
        <td>{[...Object.keys(needs).filter(k=>g[k]).map(k=>needs[k]),g.locked_table && 'Locked '+g.locked_table,g.caregiver_id && 'With '+g.caregiver_id].filter(Boolean).join(', ') || '–'}</td>
        <td><button aria-label={'Edit '+g.guest_id} onClick={()=>edit(g)}>Edit</button></td>
      </tr>)}</tbody></table></div>
    {!rows.length && <p>No guests match these filters.</p>}
  </section>;
}
