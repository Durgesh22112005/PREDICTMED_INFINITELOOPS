import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext.jsx';
import { useToast } from '../../context/ToastContext.jsx';
import { EmptyState, ErrorState, Spinner } from '../../components/common/States.jsx';
import { Field } from '../../components/common/Field.jsx';
import { PageHeader } from '../../components/common/PageHeader.jsx';
import { patientService } from '../../services/patientService.js';
import { getApiError } from '../../services/apiClient.js';
import { trustGuardService } from '../../services/trustGuardService.js';
import { formatDate } from '../../utils/format.js';
import './intelligence-workspaces.css';

const sections = [
  ['/trustguard', 'Dashboard'], ['/trustguard/runs', 'Validation runs'],
  ['/trustguard/issues', 'Data quality issues'], ['/trustguard/quarantine', 'Quarantine'],
  ['/trustguard/reports', 'Reports'],
];

function JsonValue({ value }) {
  return <pre className="phase2-json">{JSON.stringify(value ?? {}, null, 2)}</pre>;
}

function StatusPill({ value }) {
  return <span className={`phase2-status status-${String(value || 'unknown').toLowerCase().replaceAll(/[^a-z0-9]+/g, '-')}`}>{value || 'Unknown'}</span>;
}

export function TrustGuardPage() {
  const { pathname } = useLocation();
  const section = pathname === '/trustguard' ? 'dashboard' : pathname.split('/').at(-1);
  const { user } = useAuth();
  const notify = useToast();
  const [runs, setRuns] = useState([]);
  const [reports, setReports] = useState([]);
  const [issues, setIssues] = useState([]);
  const [quarantine, setQuarantine] = useState([]);
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientId] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [running, setRunning] = useState(false);
  const [saving, setSaving] = useState('');
  const [editing, setEditing] = useState('');

  async function load() {
    setLoading(true); setError('');
    try {
      const requests = [];
      if (section === 'dashboard') requests.push(trustGuardService.runs(), trustGuardService.issues(), trustGuardService.quarantine(), trustGuardService.reports());
      else if (section === 'runs') requests.push(trustGuardService.runs());
      else if (section === 'issues') requests.push(trustGuardService.issues(statusFilter));
      else if (section === 'quarantine') requests.push(trustGuardService.quarantine());
      else if (section === 'reports') requests.push(trustGuardService.reports());
      const values = await Promise.all(requests);
      if (section === 'dashboard') [setRuns, setIssues, setQuarantine, setReports].forEach((setter, index) => setter(values[index]));
      if (section === 'runs') setRuns(values[0]);
      if (section === 'issues') setIssues(values[0]);
      if (section === 'quarantine') setQuarantine(values[0]);
      if (section === 'reports') setReports(values[0]);
    } catch (err) { setError(getApiError(err)); }
    finally { setLoading(false); }
  }

  useEffect(() => { void load(); }, [section, statusFilter]);
  useEffect(() => {
    if (!['ADMIN', 'CLINICAL_REVIEWER'].includes(user.role)) return;
    patientService.list({ page: 1, page_size: 100, sort_by: 'patient_reference', sort_order: 'asc' })
      .then((result) => setPatients(result.items || []))
      .catch(() => setPatients([]));
  }, [user.role]);

  async function runValidation(event) {
    event.preventDefault();
    const selectedPatient = user.role === 'ADMIN' && patientId === '__all__' ? '' : patientId;
    if (user.role !== 'ADMIN' && !selectedPatient) { notify('Select an assigned patient before validating.', 'error'); return; }
    setRunning(true);
    try {
      const result = await trustGuardService.validate(selectedPatient || undefined);
      notify('TrustGuard validation completed.'); setPatientId(''); await load();
      if (result.validation_status) notify(`Validation status: ${result.validation_status}.`);
    } catch (err) { notify(getApiError(err), 'error'); }
    finally { setRunning(false); }
  }

  async function revalidate(recordId) {
    if (!window.confirm('Revalidate this quarantined observation using the stored source values?')) return;
    setSaving(recordId);
    try { await trustGuardService.revalidate(recordId); notify('Record revalidated.'); setEditing(''); await load(); }
    catch (err) { notify(getApiError(err), 'error'); }
    finally { setSaving(''); }
  }

  async function correct(event, recordId) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const correction = Object.fromEntries(['test_name', 'test_value', 'unit', 'observed_at'].map((key) => [key, String(form.get(key) || '').trim()]));
    if (!window.confirm('Save this corrected observation and revalidate it? The backend records correction provenance and preserves the source values.')) return;
    setSaving(recordId);
    try { await trustGuardService.correct(recordId, correction); notify('Correction saved and revalidation completed.'); setEditing(''); await load(); }
    catch (err) { notify(getApiError(err), 'error'); }
    finally { setSaving(''); }
  }

  const visibleIssues = useMemo(() => issues.filter((item) => `${item.code} ${item.category} ${item.severity} ${item.message}`.toLowerCase().includes(search.toLowerCase())), [issues, search]);
  const visibleQuarantine = useMemo(() => quarantine.filter((item) => `${item.id} ${item.lab_result_id} ${item.reason} ${item.status}`.toLowerCase().includes(search.toLowerCase())), [quarantine, search]);
  const title = { dashboard: 'TrustGuard dashboard', runs: 'Validation runs', issues: 'Data quality issues', quarantine: 'Quarantine management', reports: 'Data quality reports' }[section] || 'TrustGuard';
  const description = { dashboard: 'Review persisted validation results and start a backend validation run.', runs: 'Recent TrustGuard runs returned by the backend.', issues: 'Inspect validation issues and their recorded severity.', quarantine: 'Review quarantined observations and use only the supported correction or revalidation actions.', reports: 'Inspect persisted quality reports returned by TrustGuard and dataset imports.' }[section];

  return <>
    <PageHeader eyebrow="TRUSTGUARD · MEDICAL DATA QUALITY" title={title} description={description} />
    <nav className="phase2-tabs" aria-label="TrustGuard pages">{sections.map(([to, label]) => <Link className={pathname === to ? 'active' : ''} key={to} to={to}>{label}</Link>)}</nav>
    {section === 'dashboard' && <section className="panel phase2-run-panel"><div><div className="eyebrow">VALIDATION WORKFLOW</div><h2>Run validation on accessible observations</h2><p>The service checks persisted lab observations and reports data quality. Warnings do not represent a clinical assessment.</p></div>
      <form className="phase2-run-form" onSubmit={runValidation}>
        {user.role === 'DATA_ANALYST' ? <Field label="Assigned patient ID" name="patient_id" value={patientId} onChange={(event) => setPatientId(event.target.value)} required placeholder="Patient UUID" hint="The API will verify that this patient is assigned to your account." /> : <Field as="select" label="Patient scope" name="patient_id" value={patientId} onChange={(event) => setPatientId(event.target.value)} required={user.role !== 'ADMIN'}>
          {user.role === 'ADMIN' && <option value="__all__">All observations (administrator scope)</option>}
          {user.role !== 'ADMIN' && <option value="">Choose an assigned patient…</option>}
          {patients.map((patient) => <option key={patient.id} value={patient.id}>{patient.patient_reference}</option>)}
        </Field>}
        <button className="button primary" disabled={running}>{running ? 'Validating…' : 'Run validation'}</button>
      </form>
      {user.role === 'ADMIN' && <p className="phase2-note">An all-observations run is available to Admin only. Reviewer validation is scoped to one assigned patient.</p>}
    </section>}
    {error && <ErrorState message={error} onRetry={load} />}
    {loading ? <Spinner label="Loading TrustGuard results…" /> : <>
      {section === 'dashboard' && <>
        <div className="phase2-metrics">
          <article className="panel"><small>Runs returned</small><strong>{runs.length}</strong><span>Backend list limit: 100</span></article>
          <article className="panel"><small>Issues returned</small><strong>{issues.length}</strong><span>Backend list limit: 500</span></article>
          <article className="panel"><small>Quarantined records returned</small><strong>{quarantine.length}</strong><span>Backend list limit: 500</span></article>
          <article className="panel"><small>Latest validation</small><strong>{runs[0]?.validation_status || 'No runs yet'}</strong><span>{runs[0] ? formatDate(runs[0].completed_at || runs[0].started_at) : 'No backend result to display'}</span></article>
        </div>
        <div className="phase2-grid"><section className="panel phase2-section"><div className="panel-heading"><h2>Recent runs</h2><Link to="/trustguard/runs">View runs</Link></div><RunList runs={runs.slice(0, 5)} /></section>
          <section className="panel phase2-section"><div className="panel-heading"><h2>Recent issues</h2><Link to="/trustguard/issues">View issues</Link></div><IssueList issues={issues.slice(0, 6)} /></section></div>
      </>}
      {section === 'runs' && <RunList runs={runs} />}
      {section === 'issues' && <section className="panel phase2-section"><div className="phase2-filters"><Field label="Search loaded issues" name="issue_search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Code, category, or message" /><Field as="select" label="Issue status" name="issue_status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">All statuses</option><option value="open">Open</option><option value="resolved_on_revalidation">Resolved on revalidation</option></Field></div><IssueList issues={visibleIssues} /></section>}
      {section === 'reports' && <ReportList reports={reports} />}
      {section === 'quarantine' && <section className="phase2-record-list"><div className="phase2-filters"><Field label="Search loaded records" name="quarantine_search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Record ID, lab ID, reason, or status" /></div>
        {!visibleQuarantine.length ? <EmptyState title="No quarantined records returned" text="The backend has not returned any quarantined observations for your accessible scope." /> : visibleQuarantine.map((item) => <article className="panel phase2-record-card" key={item.id}>
          <div className="phase2-record-head"><div><div className="eyebrow">QUARANTINED OBSERVATION</div><h2>{item.reason}</h2><p>Record <code>{item.id}</code> · lab result <code>{item.lab_result_id}</code></p></div><StatusPill value={item.status} /></div>
          {item.revalidated_at && <p className="muted-cell">Revalidated {formatDate(item.revalidated_at)}</p>}
          {item.correction_provenance && Object.keys(item.correction_provenance).length > 0 && <details><summary>Correction provenance</summary><JsonValue value={item.correction_provenance} /></details>}
          <div className="phase2-actions"><button className="button secondary small" disabled={Boolean(saving)} onClick={() => void revalidate(item.id)}>{saving === item.id ? 'Working…' : 'Revalidate source values'}</button><button className="button secondary small" disabled={Boolean(saving)} onClick={() => setEditing(editing === item.id ? '' : item.id)}>{editing === item.id ? 'Cancel correction' : 'Correct observation'}</button></div>
          {editing === item.id && <form className="phase2-correction-form" onSubmit={(event) => void correct(event, item.id)}><p>Enter the corrected values. The original observation and correction history are preserved by the backend.</p><div className="phase2-form-grid"><Field label="Test name" name="test_name" required maxLength={100} /><Field label="Test value" name="test_value" required /><Field label="Unit" name="unit" required maxLength={40} /><Field label="Observed at" name="observed_at" required placeholder="ISO date/time" /></div><button className="button primary small" disabled={Boolean(saving)}>{saving === item.id ? 'Saving…' : 'Save and revalidate'}</button></form>}
        </article>)}
      </section>}
    </>}
  </>;
}

function RunList({ runs }) {
  if (!runs.length) return <EmptyState title="No validation runs returned" text="Run a validation from the TrustGuard dashboard to create a backend result." />;
  return <div className="phase2-record-list">{runs.map((run) => <article className="panel phase2-record-card" key={run.id}>
    <div className="phase2-record-head"><div><div className="eyebrow">VALIDATION RUN · {run.scope}</div><h2>{run.validation_status}</h2><p>Started {formatDate(run.started_at)}{run.completed_at ? ` · completed ${formatDate(run.completed_at)}` : ''}</p></div><StatusPill value={run.status} /></div>
    <div className="phase2-run-stats"><span><strong>{run.records_checked}</strong> checked</span><span><strong>{run.issues_found}</strong> issues</span><span><strong>{run.data_quality_score == null ? 'Not calculated' : `${run.data_quality_score}%`}</strong> quality score</span><span><strong>{run.freshness_status}</strong> freshness</span></div>
    <details><summary>Validation summaries</summary><div className="phase2-json-grid"><JsonValue value={run.missing_data_summary} /><JsonValue value={run.duplicate_summary} /><JsonValue value={run.unit_validation_summary} /></div></details>
  </article>)}</div>;
}

function IssueList({ issues }) {
  if (!issues.length) return <EmptyState title="No issues returned" text="No issue rows were returned for the selected status and accessible scope." />;
  return <div className="phase2-table-wrap"><table className="phase2-table"><thead><tr><th>Issue</th><th>Severity</th><th>Details</th><th>Status</th><th>Recorded</th></tr></thead><tbody>{issues.map((issue) => <tr key={issue.id}><td><strong>{issue.code}</strong><small>{issue.category} · lab row {issue.lab_result_id}</small></td><td><StatusPill value={issue.severity} /></td><td><span>{issue.message}</span>{Object.keys(issue.details || {}).length > 0 && <details><summary>Backend details</summary><JsonValue value={issue.details} /></details>}</td><td><StatusPill value={issue.status} /></td><td>{formatDate(issue.created_at)}</td></tr>)}</tbody></table></div>;
}

function ReportList({ reports }) {
  if (!reports.length) return <EmptyState title="No quality reports returned" text="Reports appear after TrustGuard runs or dataset imports." />;
  return <div className="phase2-record-list">{reports.map((report) => <article className="panel phase2-record-card" key={report.id}><div className="phase2-record-head"><div><div className="eyebrow">QUALITY REPORT</div><h2>Run {report.run_id}</h2><p>Created {formatDate(report.created_at)} · report {report.id}</p></div></div><JsonValue value={report.summary} /></article>)}</div>;
}
