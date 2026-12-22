import './workflow.css';

import { useEffect, useRef, useState } from 'react';

import { useSearchParams } from 'react-router-dom';

import api, { getApiError } from '../services/apiClient.js';

import { patientService } from '../services/patientService.js';

import { useAuth } from '../context/AuthContext.jsx';

import { PageHeader } from '../components/common/PageHeader.jsx';

import { Field } from '../components/common/Field.jsx';

import { CareGapEvidence } from './CareGapEvidence.jsx';
import { ReviewEvidence } from './ReviewEvidence.jsx';
import { WorkflowOverview, CareGapHistory } from './WorkflowOverview.jsx';

import { formatDate } from '../utils/format.js';

const transitions = { PENDING: ['IN_REVIEW', 'ESCALATED'], IN_REVIEW: ['PENDING', 'APPROVED', 'REJECTED', 'ESCALATED'], ESCALATED: ['IN_REVIEW', 'APPROVED', 'REJECTED'], APPROVED: ['ESCALATED'], REJECTED: ['ESCALATED'] };

export function CareWorkflowPage() {

  const { user } = useAuth();

  const [params] = useSearchParams();

  const [revision, setRevision] = useState(0);

  const [success, setSuccess] = useState('');

  const [caseOffset, setCaseOffset] = useState(0);

  const [gapOffset, setGapOffset] = useState(0);

  const [patients, setPatients] = useState([]);

  const [patient, setPatient] = useState(params.get('patient') || '');

  const [cases, setCases] = useState([]);

  const [gaps, setGaps] = useState([]);

  const [team, setTeam] = useState([]);

  const [selected, setSelected] = useState('');

  const [history, setHistory] = useState([]);

  const [selectedGap, setSelectedGap] = useState('');
  const [focusedGap, setFocusedGap] = useState(null);
  const [loadedListKey, setLoadedListKey] = useState('');
  const [evidenceKey, setEvidenceKey] = useState('');
  const requestId = useRef(0);
  const activeScope = useRef('');
  const [focusedCase, setFocusedCase] = useState(null);

  const [evidence, setEvidence] = useState(null);

  const [interventions, setInterventions] = useState({});

  const [error, setError] = useState('');

  const [busy, setBusy] = useState(false);

  const [note, setNote] = useState('');

  const reviewer = ['ADMIN', 'CLINICAL_REVIEWER'].includes(user.role);

  const assigner = reviewer || user.role === 'ADMIN';

  const listKey = JSON.stringify([patient, caseOffset, gapOffset, selectedGap]);
  const scope = JSON.stringify([listKey, selected]);
  activeScope.current = scope;
  const listsReady = loadedListKey === listKey;
  const evidenceReady = evidenceKey === JSON.stringify([patient, selected]);
  const current = listsReady ? cases.find((row) => row.id === selected) || (focusedCase?.id === selected ? focusedCase : null) : null;
  const visibleGaps = listsReady ? (focusedGap && !gaps.some((row) => row.id === focusedGap.id) ? [focusedGap, ...gaps] : gaps) : [];

  useEffect(() => {

    let active = true;

    async function allPatients() {

      const collected = []; let page = 1;

      while (true) {

        const data = await patientService.list({ page_size: 100, page });

        collected.push(...data.items);

        if (data.items.length < 100 || collected.length >= data.total) break;

        page += 1;

      }

      if (active) setPatients(collected);

    }

    allPatients().catch((err) => { if (active) setError(getApiError(err)); });

    return () => { active = false; };

  }, []);

  async function load() {
    const token = ++requestId.current;
    const expectedScope = scope;
    const isCurrent = () => token === requestId.current && activeScope.current === expectedScope;
    setEvidence(null); setHistory([]); setEvidenceKey('');
    if (!patient) { setCases([]); setGaps([]); setFocusedGap(null); setLoadedListKey(listKey); return; }
    try {
      const [reviews, followUps, members] = await Promise.all([
        api.get('/review-cases', { params: { patient_id: patient, offset: caseOffset, limit: 20 } }),
        api.get('/care-gaps', { params: { patient_id: patient, offset: gapOffset, limit: 20 } }),
        assigner ? api.get(`/patients/${patient}/care-team`) : Promise.resolve({ data: [] }),
      ]);
      let gapRecord = selectedGap ? followUps.data.find((row) => row.id === selectedGap) : null;
      if (selectedGap && !gapRecord) gapRecord = (await api.get(`/care-gaps/${selectedGap}`)).data;
      if (gapRecord?.patient_id && gapRecord.patient_id !== patient) throw new Error('Care gap does not match selected patient');
      const allGaps = gapRecord && !followUps.data.some((row) => row.id === gapRecord.id) ? [gapRecord, ...followUps.data] : followUps.data;
      const actions = await Promise.all(allGaps.map(async (gap) => [gap.id, (await api.get(`/care-gaps/${gap.id}/interventions`)).data]));
      let caseRecord = null; let caseHistory = []; let caseEvidence = null;
      if (selected) {
        caseRecord = reviews.data.find((row) => row.id === selected) || (await api.get(`/review-cases/${selected}`)).data;
        if (caseRecord?.patient_id && caseRecord.patient_id !== patient) throw new Error('Review does not match selected patient');
        const [historyResult, evidenceResult] = await Promise.all([api.get(`/review-cases/${selected}/history`), api.get(`/review-cases/${selected}/evidence`)]);
        caseHistory = historyResult.data; caseEvidence = evidenceResult.data;
      }
      if (!isCurrent()) return;
      setCases(reviews.data); setGaps(followUps.data); setTeam(members.data);
      setFocusedCase(caseRecord); setFocusedGap(gapRecord); setLoadedListKey(listKey);
      setInterventions(Object.fromEntries(actions)); setHistory(caseHistory); setEvidence(caseEvidence);
      setEvidenceKey(JSON.stringify([patient, selected]));
    } catch (err) { if (isCurrent()) throw err; }
  }
  useEffect(() => {
    let active = true; setBusy(true); setError('');
    load().catch((err) => { if (active) setError(getApiError(err)); }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; requestId.current += 1; };
  }, [patient, selected, selectedGap, caseOffset, gapOffset]);

  async function act(operation, { clearNote = false, confirm = '' } = {}) {

    if (confirm && !window.confirm(confirm)) return;

    setBusy(true); setError(''); setSuccess('');

    try { await operation(); await load(); setRevision((value) => value + 1); setSuccess('Change saved successfully.'); if (clearNote) setNote(''); }

    catch (err) { setError(getApiError(err)); }

    finally { setBusy(false); }

  }

  function changePatient(value) {
    requestId.current += 1; setCaseOffset(0); setGapOffset(0); setNote(''); setSuccess('');
    setSelected(''); setSelectedGap(''); setCases([]); setGaps([]); setTeam([]); setInterventions({});
    setLoadedListKey(''); setFocusedCase(null); setFocusedGap(null); setEvidence(null); setEvidenceKey(''); setHistory([]); setPatient(value);
  }
  function selectCase(id) { setNote(''); setEvidence(null); setHistory([]); setEvidenceKey(''); setSelected(id); }


  return <>

    <PageHeader title="Review and follow-up" description="An Admin or Clinical Reviewer records review decisions. Care Managers coordinate approved follow-up for assigned patients." />

    {busy && <p role="status">Loading workflow...</p>}

    {success && <p role="status">{success}</p>}

    <WorkflowOverview revision={revision} disabled={busy} onOpen={(patientId, caseId, gapId) => { changePatient(patientId); setSelected(caseId || ''); setSelectedGap(gapId || ''); }} />

    {error && <p role="alert" className="form-error">{error}</p>}

    <section className="panel workflow-panel">

      <Field as="select" label="Patient" value={patient} onChange={(event) => changePatient(event.target.value)} disabled={busy}>

        <option value="">Choose an accessible patient</option>{patients.map((row) => <option key={row.id} value={row.id}>{row.patient_reference}</option>)}

      </Field>

      {patient && <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void act(() => api.post('/review-cases', { patient_id: patient, title: String(form.get('title')), ...(params.get('patient') === patient && params.get('orchestration') ? { orchestration_run_id: params.get('orchestration') } : {}), ...(params.get('patient') === patient && params.get('prediction') ? { prediction_id: params.get('prediction') } : {}) })); }}>

        <Field label="Review title" name="title" required maxLength={200} defaultValue="Patient evidence review" />

        <p>{params.get('patient') === patient && params.get('prediction') ? 'This review will link the prediction selected in the patient workspace.' : params.get('patient') === patient && params.get('orchestration') ? 'This review will include the selected orchestration and its agent evidence.' : 'This review will include the patient evidence without a linked prediction.'}</p>

        <button className="button primary" disabled={busy}>Request human review</button>

      </form>}

    </section>

    {patient && <section className="panel workflow-panel">

      <h2>Review cases</h2>

      {listsReady && !cases.length && <p>No review cases for this patient.</p>}

      {(listsReady ? cases : []).map((row) => <button key={row.id} className="button secondary" disabled={busy} onClick={() => selectCase(row.id)}>{row.title} · {row.status}</button>)}

      {current && <>

        <p>Patient {patients.find((row) => row.id === patient)?.patient_reference || patient} | Created {formatDate(current.created_at)} | Updated {formatDate(current.updated_at)}</p><p>Case reference: {current.id}</p><h3>{current.title} · {current.status}</h3>

        <p>{current.assigned_reviewer_id ? `Assigned reviewer ${team.find((row) => row.id === current.assigned_reviewer_id)?.full_name || current.assigned_reviewer_id}` : 'Awaiting reviewer assignment'}</p>

        {assigner && <Field as="select" label="Assign clinical reviewer" value={current.assigned_reviewer_id || ''} disabled={busy} onChange={(event) => { const id = event.target.value; void act(() => api.post(`/review-cases/${selected}/assign`, { reviewer_id: id || null })); }}><option value="">Unassigned reviewer</option>{team.filter((row) => ['ADMIN', 'CLINICAL_REVIEWER'].includes(row.role)).map((row) => <option key={row.id} value={row.id}>{row.full_name}</option>)}</Field>}

        {assigner && <Field as="select" label="Assign review Care Manager" value={current.assigned_care_manager_id || ''} disabled={busy} onChange={(event) => void act(() => api.post(`/review-cases/${selected}/assign`, { care_manager_id: event.target.value || null }))}><option value="">Unassigned</option>{team.filter((row) => row.role === 'CARE_MANAGER').map((row) => <option key={row.id} value={row.id}>{row.full_name}</option>)}</Field>}

        <Field as="textarea" label="Review note" value={note} disabled={busy} onChange={(event) => setNote(event.target.value)} maxLength={2000} />

        <button className="button secondary" disabled={busy || !note.trim()} onClick={() => void act(() => api.post(`/review-cases/${selected}/notes`, { note }), { clearNote: true })}>Add note</button>

        {reviewer && (user.role === 'ADMIN' || !current.assigned_reviewer_id || current.assigned_reviewer_id === user.id) && transitions[current.status]?.map((status) => <button key={status} className="button secondary" disabled={busy || !evidenceReady || !note.trim()} onClick={() => void act(() => api.patch(`/review-cases/${selected}/status`, { status, note }), { clearNote: true, confirm: `Record review status ${status.replaceAll('_', ' ')}? This decision will be recorded in history.` })}>{status.replaceAll('_', ' ')}</button>)}

        {evidenceReady && evidence && <ReviewEvidence evidence={evidence} />}

        <details><summary>Decision history</summary>{(evidenceReady ? history : []).map((row) => <p key={row.id}>{formatDate(row.created_at)} · {row.action} {row.to_status} | Actor {row.actor_id || 'unavailable'} · {row.note}</p>)}</details>

        {evidenceReady && current.status === 'APPROVED' && <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); const description = String(form.get('description')); void act(() => api.post('/care-gaps', { patient_id: patient, review_case_id: selected, category: 'REVIEW_FOLLOW_UP', description, evidence_type: 'review_case', evidence_ref: selected, recommended_actions: [description] })); }}>

          <Field label="Follow-up suggestion" name="description" required maxLength={2000} />

          <button className="button primary" disabled={busy}>Propose follow-up from approved review</button>

        </form>}

      </>}

      <div className="workflow-pager"><button className="button secondary" disabled={busy || !caseOffset} onClick={() => { setSelected(''); setCaseOffset(Math.max(0, caseOffset - 20)); }}>Previous patient reviews</button><span>Page {caseOffset / 20 + 1}</span><button className="button secondary" disabled={busy || cases.length < 20} onClick={() => { setSelected(''); setCaseOffset(caseOffset + 20); }}>Next patient reviews</button></div>

    </section>}

    {patient && <section className="panel workflow-panel"><h2>Follow-up coordination</h2>

      <button className="button secondary" disabled={busy} onClick={() => void act(() => api.post('/care-gaps/suggest', null, { params: { patient_id: patient } }))}>Suggest gaps from recorded evidence</button>

      <details><summary>Create an evidence-linked care gap</summary><form onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); void act(() => api.post('/care-gaps', { patient_id: patient, ...values, recommended_actions: [values.recommendation], recommendation: undefined })); }}><Field label="Care-gap category" name="category" required maxLength={60} /><Field label="Care-gap description" name="description" required maxLength={4000} /><Field as="select" label="Evidence type" name="evidence_type">{['lab_result', 'validation_issue', 'validation_run', 'patient_feature', 'prediction', 'review_case', 'orchestration_run', 'agent_execution'].map((type) => <option key={type}>{type}</option>)}</Field><Field label="Evidence record ID" name="evidence_ref" required maxLength={160} /><Field label="Recommended coordination action" name="recommendation" required maxLength={2000} /><button className="button primary" disabled={busy}>Create care-gap proposal</button></form></details>{listsReady && !visibleGaps.length && <p>No follow-up suggestions available to your account.</p>}

      {visibleGaps.map((gap) => <article key={gap.id} className="panel workflow-panel" aria-label={gap.id === selectedGap ? 'Selected care gap' : 'Care gap'}>
        {gap.id === selectedGap && <p role="status">Selected care gap: {gap.id}</p>}

        <h3>{gap.description}</h3><p>Evidence {gap.evidence_type}  |  {gap.evidence_ref}</p><p>Owner {(gap.assigned_to === user.id ? user.full_name : team.find((row) => row.id === gap.assigned_to)?.full_name) || gap.assigned_to || 'unassigned'}  |  Recommended actions: {gap.recommended_actions?.join('; ')}</p><CareGapEvidence id={gap.id} /><CareGapHistory id={gap.id} revision={revision} /><p>{gap.approval_status} · {gap.status} · Follow-up {gap.follow_up_at ? formatDate(gap.follow_up_at) : 'not scheduled'}</p>

        {assigner && <Field as="select" label={`Care Manager for ${gap.description}`} disabled={busy} value={gap.assigned_to || ''} onChange={(event) => { const id = event.target.value; void act(() => api.patch(`/care-gaps/${gap.id}`, { assigned_to: id || null })); }}><option value="">Unassigned</option>{team.filter((row) => ['ADMIN', 'CARE_MANAGER'].includes(row.role)).map((row) => <option key={row.id} value={row.id}>{row.full_name}</option>)}</Field>}

        {reviewer && gap.approval_status === 'PENDING' && <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void act(() => api.post(`/care-gaps/${gap.id}/approval`, { decision: form.get('decision'), note: form.get('note') }), { confirm: 'Record this care-gap approval decision?' }); }}>

          <Field label="Suggestion decision note" name="note" required maxLength={2000} /><Field as="select" label="Decision" name="decision"><option>APPROVED</option><option>REJECTED</option></Field><button className="button secondary" disabled={busy}>Record suggestion decision</button>

        </form>}

        {gap.approval_status === 'APPROVED' && !['COMPLETED', 'CLOSED'].includes(gap.status) && <>

          <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void act(() => api.patch(`/care-gaps/${gap.id}`, { follow_up_at: new Date(String(form.get('date'))).toISOString(), note: 'Follow-up scheduled' })); }}><Field label="Follow-up date" name="date" type="datetime-local" required /><button className="button secondary" disabled={busy}>Schedule follow-up</button></form>

          {gap.status !== 'IN_PROGRESS' && <button className="button secondary" disabled={busy} onClick={() => void act(() => api.patch(`/care-gaps/${gap.id}`, { status: 'IN_PROGRESS' }))}>Start coordination</button>}

          <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void act(() => api.post(`/care-gaps/${gap.id}/interventions`, { description: form.get('description') })); }}><Field label="Proposed follow-up action" name="description" required maxLength={2000} /><button className="button secondary" disabled={busy}>Propose action</button></form>

          {gap.status === 'IN_PROGRESS' && <button className="button secondary" disabled={busy} onClick={() => void act(() => api.patch(`/care-gaps/${gap.id}`, { status: 'COMPLETED', note: 'Coordination completed' }), { confirm: 'Mark coordination completed?' })}>Complete coordination</button>}

        </>}

        {(interventions[gap.id] || []).map((action) => <div key={action.id}><p>Owner {gap.assigned_to === user.id ? user.full_name : team.find((row) => row.id === gap.assigned_to)?.full_name || gap.assigned_to || 'unassigned'} | Due {gap.follow_up_at ? formatDate(gap.follow_up_at) : 'not scheduled'}</p><p>Approval: {action.approval_note || 'pending'} | Completion: {action.completion_note || 'not completed'}</p><p>{action.description} · {action.status}</p>

          {(action.status === 'APPROVED' || (reviewer && action.status === 'PROPOSED')) && <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); const endpoint = action.status === 'APPROVED' ? 'complete' : 'decision'; const payload = { note: form.get('note'), ...(endpoint === 'decision' ? { decision: form.get('decision') } : {}) }; void act(() => api.post(`/care-gaps/${gap.id}/interventions/${action.id}/${endpoint}`, payload), { confirm: endpoint === 'decision' ? 'Record this intervention decision?' : 'Record this intervention as completed?' }); }}><Field label="Action note" name="note" required maxLength={2000} />{action.status === 'PROPOSED' && <Field as="select" label="Action decision" name="decision"><option>APPROVED</option><option>REJECTED</option></Field>}<button className="button secondary" disabled={busy}>{action.status === 'APPROVED' ? 'Record completion' : 'Record reviewer decision'}</button></form>}

        </div>)}

        {gap.status !== 'CLOSED' && <button className="button secondary" disabled={busy} onClick={() => void act(() => api.patch(`/care-gaps/${gap.id}`, { status: 'CLOSED', note: 'Closed after coordination review' }), { confirm: 'Close this care gap? It cannot be reopened.' })}>Close care gap</button>}

        {gap.status === 'COMPLETED' && <button className="button secondary" disabled={busy} onClick={() => void act(() => api.patch(`/care-gaps/${gap.id}`, { status: 'IN_PROGRESS', note: 'Coordination reopened' }), { confirm: 'Reopen coordination?' })}>Reopen coordination</button>}

      </article>)}

      <div className="workflow-pager"><button className="button secondary" disabled={busy || !gapOffset} onClick={() => { setSelectedGap(''); setGapOffset(Math.max(0, gapOffset - 20)); }}>Previous patient gaps</button><span>Page {gapOffset / 20 + 1}</span><button className="button secondary" disabled={busy || gaps.length < 20} onClick={() => { setSelectedGap(''); setGapOffset(gapOffset + 20); }}>Next patient gaps</button></div>

    </section>}

  </>;

}

