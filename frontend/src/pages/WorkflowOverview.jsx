import { useEffect, useState } from 'react';
import api, { getApiError } from '../services/apiClient.js';
import { Field } from '../components/common/Field.jsx';
import { formatDate } from '../utils/format.js';

export function WorkflowOverview({ revision, onOpen, disabled = false }) {
  const [summary, setSummary] = useState(null);
  const [rows, setRows] = useState([]);
  const [kind, setKind] = useState('review-cases');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true; setBusy(true); setError(''); setRows([]);
    Promise.all([api.get('/care-workflow/summary'), api.get(`/${kind}`, { params: { offset, limit: 20, ...(status ? { status_filter: status } : {}) } })])
      .then(([counts, queue]) => { if (active) { setSummary(counts.data); setRows(queue.data); } })
      .catch((err) => { if (active) setError(getApiError(err)); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [revision, kind, status, offset]);
  return <section className="panel workflow-panel"><h2>Accessible workflow overview</h2>
    {error && <p role="alert">{error}</p>}{busy && <p role="status">Loading queue…</p>}
    {summary && <><h3>Reviews</h3><div className="workflow-counts">{['PENDING', 'IN_REVIEW', 'APPROVED', 'REJECTED', 'ESCALATED'].map((value) => <span key={value}>{value.replaceAll('_', ' ')}: {summary.reviews?.[value] || 0}</span>)}</div><h3>Care gaps</h3><div className="workflow-counts">{['OPEN', 'ASSIGNED', 'IN_PROGRESS', 'COMPLETED', 'CLOSED'].map((value) => <span key={value}>{value.replaceAll('_', ' ')}: {summary.care_gaps?.[value] || 0}</span>)}<span>Overdue: {summary.overdue || 0}</span></div>
      <details><summary>Recent clinical decisions</summary>{!summary.recent_decisions?.length && <p>No decisions recorded.</p>}{summary.recent_decisions?.map((row) => <p key={row.id}>{row.title} · {row.status} · {formatDate(row.completed_at)} <button className="button secondary" disabled={busy || disabled} onClick={() => onOpen(row.patient_id, row.id)}>Open decision</button></p>)}</details></>}
    <Field as="select" label="Queue" value={kind} onChange={(event) => { setKind(event.target.value); setStatus(''); setOffset(0); }}><option value="review-cases">Review cases</option><option value="care-gaps">Care gaps</option></Field>
    <Field as="select" label="Queue status" value={status} onChange={(event) => { setStatus(event.target.value); setOffset(0); }}><option value="">All statuses</option>{(kind === 'review-cases' ? ['PENDING', 'IN_REVIEW', 'APPROVED', 'REJECTED', 'ESCALATED'] : ['OPEN', 'ASSIGNED', 'IN_PROGRESS', 'COMPLETED', 'CLOSED']).map((value) => <option key={value}>{value}</option>)}</Field>
    {!busy && !rows.length && <p>No accessible records match this queue.</p>}
    {rows.map((row) => <p key={row.id}>{row.title || row.description} · {row.status} <button className="button secondary" disabled={busy || disabled} onClick={() => onOpen(row.patient_id, kind === 'review-cases' ? row.id : '', kind === 'care-gaps' ? row.id : '')}>Open record</button></p>)}
    <div className="workflow-pager"><button className="button secondary" disabled={busy || !offset} onClick={() => setOffset(Math.max(0, offset - 20))}>Previous records</button><span>Page {offset / 20 + 1}</span><button className="button secondary" disabled={busy || rows.length < 20} onClick={() => setOffset(offset + 20)}>Next records</button></div>
  </section>;
}

export function CareGapHistory({ id, revision }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true; setError('');
    api.get(`/care-gaps/${id}/history`).then(({ data }) => { if (active) setRows(data); }).catch((err) => { if (active) setError(getApiError(err)); });
    return () => { active = false; };
  }, [id, revision]);
  return <details><summary>Care-gap and intervention history</summary>{error && <p role="alert">{error}</p>}{!rows && !error && <p>Loading history…</p>}{rows?.map((row) => <p key={row.id}>{formatDate(row.created_at)} · {row.action} · Actor {row.actor_id || 'unavailable'} · {row.note}<br />{JSON.stringify(row.metadata_json)}</p>)}{rows?.length === 0 && <p>No history recorded.</p>}</details>;
}
