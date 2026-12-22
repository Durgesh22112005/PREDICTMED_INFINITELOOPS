import { useEffect, useState } from 'react';
import api, { getApiError } from '../services/apiClient.js';
import { ReviewEvidence } from './ReviewEvidence.jsx';

export function CareGapEvidence({ id }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!open) return;
    let active = true; setData(null); setError('');
    api.get(`/care-gaps/${id}/evidence`).then(({ data: result }) => { if (active) setData(result); })
      .catch((err) => { if (active) setError(getApiError(err)); });
    return () => { active = false; };
  }, [id, open, attempt]);
  return <div><button className="button secondary" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide care-gap evidence' : 'View care-gap evidence'}</button>
    {open && <section aria-label="Care-gap source evidence">
      {error ? <><p role="alert">{error}</p><button className="button secondary" onClick={() => setAttempt(attempt + 1)}>Retry evidence</button></> : !data ? <p role="status">Loading source evidence…</p> : <>
        <h4>{data.evidence_type} · {data.evidence_ref}</h4>
        <dl className="monitoring-facts">{Object.entries(data.record || {}).filter(([key]) => key !== 'review_evidence').map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{value == null ? 'Unavailable' : typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd></div>)}</dl>
        {data.record?.review_evidence && <ReviewEvidence evidence={data.record.review_evidence} />}
      </>}
    </section>}
  </div>;
}
