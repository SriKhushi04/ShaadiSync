import { useEffect, useRef, useState } from 'react';
import { previewInput } from '../api';

export function Editor({ title, close, children }) {
  const dialog = useRef(null);
  useEffect(()=>{
    const el = dialog.current;
    el.showModal();
    return ()=>el.close();
  },[]);
  return <dialog ref={dialog} aria-label={title} onCancel={close}>
    <div className="tools"><h2>{title}</h2><button onClick={close}>Close</button></div>
    {children}
  </dialog>;
}

export function ImportForm({ eventId, save }) {
  const [preview,setPreview] = useState(null);
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    const fields = new FormData(e.currentTarget);
    setError('');
    setBusy(true);
    try {
      if (preview) {
        await save(preview);
        return;
      }
      const links = fields.get('relationships');
      const data = await previewInput(eventId, {
        guests_csv: await fields.get('guests').text(),
        venue: JSON.parse(await fields.get('venue').text()),
        relationships: links.name ? JSON.parse(await links.text()) : [],
      });
      setPreview(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return <form onSubmit={submit} onChange={()=>setPreview(null)}>
    <fieldset disabled={busy}>
      <label>guests.csv<input type="file" required name="guests" accept=".csv"/></label>
      <label>venue.json<input type="file" required name="venue" accept=".json"/></label>
      <label>relationships.json (optional)<input type="file" name="relationships" accept=".json"/></label>
    </fieldset>
    {preview && <p>{preview.venue.venue_id} · {preview.confirmed_count} confirmed of {preview.guest_count} guests · {preview.venue.tables.length} tables · {preview.relationships.length} relationships</p>}
    {error && <p role="alert">{error}</p>}
    <button className="primary" disabled={busy}>{preview ? 'Create separate event' : 'Preview input'}</button>
  </form>;
}
