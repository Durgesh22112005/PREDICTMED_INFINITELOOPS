import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { agentService } from '../../services/agentService.js';
import { patientService } from '../../services/patientService.js';
import { getApiError } from '../../services/apiClient.js';
import { useAuth } from '../../context/AuthContext.jsx';
import { PageHeader } from '../../components/common/PageHeader.jsx';
import { Field } from '../../components/common/Field.jsx';
import { Spinner, ErrorState, EmptyState } from '../../components/common/States.jsx';
import { formatDate } from '../../utils/format.js';
import './agents.css';

const PAGE_SIZE = 10;
const terminal = (status) => status !== 'RUNNING';

function Status({ value }) { return <span className={`agent-status agent-status-${String(value).toLowerCase()}`}>{value?.replaceAll('_', ' ') || 'Not executed'}</span>; }
function Json({ value }) { return <pre className="agent-json">{JSON.stringify(value, null, 2)}</pre>; }
function Duration({ value }) { return <span>{value == null ? 'Unavailable' : `${value} ms`}</span>; }
function Safety() { return <p className="agent-safety">Human review required. Agent outputs describe evidence and suggest review work. Clinical decisions remain with an authorised reviewer.</p>; }
function Tabs() { return <nav className="agent-tabs" aria-label="Agentic Intelligence pages"><Link to="/agents">Agents</Link><Link to="/agents/run">Run an agent</Link><Link to="/orchestrations">Orchestration</Link><Link to="/orchestrations/history">Run history</Link></nav>; }
function Pagination({ offset, count, busy, setOffset }) { return <div className="agent-pagination"><button className="button secondary small" disabled={busy || !offset} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button><span>Page {offset / PAGE_SIZE + 1}</span><button className="button secondary small" disabled={busy || count < PAGE_SIZE} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></div>; }

function usePatients() {
  const [patients, setPatients] = useState([]);
  const [error, setError] = useState('');
  const [offset, setOffset] = useState(1);
  const [pages, setPages] = useState(1);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let live = true; setLoading(true); setError('');
    patientService.list({ page: offset, page_size: 100, sort_by: 'patient_reference', sort_order: 'asc' }).then((result) => {
      if (live) { setPatients(result.items); setPages(result.pages || 1); }
    }).catch((err) => { if (live) setError(getApiError(err)); }).finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [offset]);
  return { patients, error, loading, offset, pages, setOffset };
}
function PatientSelect({ source, value, onChange, disabled = false, optional = false }) {
  return <div>{source.error && <p role="alert">{source.error}</p>}<Field as="select" label="Patient" value={value} onChange={(event) => onChange(event.target.value)} required={!optional} disabled={disabled || source.loading}><option value="">{optional ? 'All accessible patients' : source.loading ? 'Loading patients…' : 'Choose an assigned patient'}</option>{source.patients.map((patient) => <option key={patient.id} value={patient.id}>{patient.patient_reference}</option>)}</Field>{source.pages > 1 && <div className="agent-pagination"><button type="button" className="button secondary small" disabled={disabled || source.offset <= 1} onClick={() => { onChange(''); source.setOffset(source.offset - 1); }}>Previous patients</button><span>Patient page {source.offset} of {source.pages}</span><button type="button" className="button secondary small" disabled={disabled || source.offset >= source.pages} onClick={() => { onChange(''); source.setOffset(source.offset + 1); }}>Next patients</button></div>}</div>;
}

export function AgentDashboard() {
  const [agents, setAgents] = useState([]);
  const [last, setLast] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(true);
  useEffect(() => {
    let live = true;
    agentService.definitions().then(async (definitions) => {
      const latest = await Promise.all(definitions.map(async (agent) => [agent.code, (await agentService.history(agent.code, { limit: 1 }))[0]]));
      if (live) { setAgents(definitions); setLast(Object.fromEntries(latest)); }
    }).catch((err) => { if (live) setError(getApiError(err)); }).finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, []);
  return <><PageHeader eyebrow="AGENTIC INTELLIGENCE" title="Specialist agents" description="Six deterministic agents reuse stored laboratory evidence, TrustGuard, patient features and model services." /><Tabs /><Safety />
    {busy ? <Spinner label="Loading agents…" /> : error ? <ErrorState message={error} /> : !agents.length ? <EmptyState title="No agents registered" text="Agent definitions are returned by the backend." /> : <div className="agent-grid">{agents.map((agent) => <article className="panel agent-panel" key={agent.code}><h2>{agent.name}</h2><p>{agent.responsibility}</p><Status value={last[agent.code]?.status} /><p>Last execution {last[agent.code] ? formatDate(last[agent.code].started_at) : 'No execution returned'}</p><div className="agent-actions">{agent.is_active && <Link className="button primary" to={`/agents/run?agent=${agent.code}`}>Run Agent</Link>}{last[agent.code] && <Link className="button secondary" to={`/agent-executions/${last[agent.code].id}`}>View latest execution</Link>}</div></article>)}</div>}
  </>;
}

export function AgentRunPage() {
  const [params] = useSearchParams();
  const source = usePatients();
  const navigate = useNavigate();
  const [agents, setAgents] = useState([]);
  const [code, setCode] = useState(params.get('agent') || 'data_quality');
  const [patient, setPatient] = useState('');
  const [history, setHistory] = useState([]);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const requestKey = useRef(null);
  useEffect(() => { let live = true; agentService.definitions().then((value) => { if (live) setAgents(value); }).catch((err) => { if (live) setError(getApiError(err)); }); return () => { live = false; }; }, []);
  useEffect(() => {
    let live = true; setLoading(true); setHistory([]); setError(''); requestKey.current = null;
    agentService.history(code, { patient_id: patient || undefined, offset, limit: PAGE_SIZE }).then((value) => { if (live) setHistory(value); }).catch((err) => { if (live) setError(getApiError(err)); }).finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [code, patient, offset]);
  async function run(event) {
    event.preventDefault(); setBusy(true); setError(''); requestKey.current ||= crypto.randomUUID();
    try { const result = await agentService.execute(code, { patient_id: patient, idempotency_key: requestKey.current }); requestKey.current = null; navigate(`/agent-executions/${result.id}`); }
    catch (err) { setError(getApiError(err)); }
    finally { setBusy(false); }
  }
  return <><PageHeader eyebrow="AGENTIC INTELLIGENCE" title="Run an agent" description="Select an accessible patient and a specialist. Execution results and evidence are persisted by the API." /><Tabs /><Safety />
    <form className="panel agent-panel agent-form" onSubmit={run}><PatientSelect source={source} value={patient} onChange={(value) => { setPatient(value); setOffset(0); }} disabled={busy} /><Field as="select" label="Agent" value={code} onChange={(event) => { setCode(event.target.value); setOffset(0); }} disabled={busy} required>{agents.filter((agent) => agent.is_active).map((agent) => <option key={agent.code} value={agent.code}>{agent.name}</option>)}</Field><button className="button primary" disabled={busy || !patient || !agents.length}>{busy ? 'Executing agent…' : 'Start execution'}</button></form>
    {error && <ErrorState message={error} />}<section className="panel agent-panel"><h2>Execution history</h2>{loading ? <Spinner label="Loading execution history…" /> : !history.length ? <p>No executions returned for this selection.</p> : <div className="agent-table-wrap"><table><thead><tr><th>Started</th><th>Status</th><th>Duration</th><th>Attempt</th><th>Details</th></tr></thead><tbody>{history.map((row) => <tr key={row.id}><td>{formatDate(row.started_at)}</td><td><Status value={row.status} /></td><td><Duration value={row.duration_ms} /></td><td>{row.attempt_count}</td><td><Link to={`/agent-executions/${row.id}`}>View execution</Link></td></tr>)}</tbody></table></div>}<Pagination offset={offset} count={history.length} busy={loading || busy} setOffset={setOffset} /></section>
  </>;
}

function Evidence({ rows }) {
  const unique = [...new Map(rows.map((row) => [`${row.evidence_type}:${row.evidence_ref}`, row])).values()];
  return <section className="panel agent-panel"><h2>Evidence references</h2>{!rows.length ? <p>No supporting evidence was returned. Inspect the execution limitations.</p> : <ul className="agent-evidence">{unique.map((row) => <li key={row.id}><strong>{row.evidence_type.replaceAll('_', ' ')}</strong><code>{row.evidence_ref}</code>{Object.keys(row.details || {}).length > 0 && <Json value={row.details} />}</li>)}</ul>}</section>;
}
function Output({ value }) {
  return <section className="panel agent-panel"><h2>Execution output</h2>{value.summary && <p>{value.summary}</p>}{value.findings?.length > 0 && <details open><summary>Findings</summary>{value.findings.map((finding, index) => <Json value={finding} key={index} />)}</details>}{value.recommendations?.length > 0 && <><h3>Recommendations for review</h3><ul>{value.recommendations.map((text, index) => <li key={index}>{text}</li>)}</ul></>}{value.limitations?.length > 0 && <><h3>Limitations and warnings</h3><ul>{value.limitations.map((text, index) => <li key={index}>{text}</li>)}</ul></>}</section>;
}

export function AgentExecutionPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [execution, setExecution] = useState(null);
  const [evidence, setEvidence] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true; let timer; setExecution(null); setError('');
    async function load() { try { const [result, refs] = await Promise.all([agentService.execution(id), agentService.executionEvidence(id)]); if (!live) return; setExecution(result); setEvidence(refs); if (!terminal(result.status)) timer = setTimeout(load, 2000); } catch (err) { if (live) setError(getApiError(err)); } }
    void load(); return () => { live = false; clearTimeout(timer); };
  }, [id]);
  async function retry() { setBusy(true); setError(''); try { const row = await agentService.retry(id); navigate(`/agent-executions/${row.id}`); } catch (err) { setError(getApiError(err)); } finally { setBusy(false); } }
  return <><PageHeader eyebrow="AGENTIC INTELLIGENCE" title="Agent execution" description="Persisted inputs, results, errors and source references." /><Tabs /><Safety />{error && <ErrorState message={error} />}{!execution ? !error && <Spinner label="Loading execution…" /> : <><section className="panel agent-panel"><Status value={execution.status} /><p>Execution <code>{execution.id}</code></p><p>Started {formatDate(execution.started_at)} · Completed {execution.completed_at ? formatDate(execution.completed_at) : 'Not completed'}</p><p>Duration <Duration value={execution.duration_ms} /> · Attempt {execution.attempt_count}</p>{execution.input_data.retry_of_execution && <Link to={`/agent-executions/${execution.input_data.retry_of_execution}`}>View previous attempt</Link>}<details><summary>Input summary</summary><Json value={execution.input_data} /></details>{Object.keys(execution.error_details || {}).length > 0 && <div role="alert"><h3>Execution error</h3><Json value={execution.error_details} /></div>}{execution.retryable && execution.status === 'FAILED' && <button className="button primary" disabled={busy} onClick={() => void retry()}>{busy ? 'Retrying…' : 'Retry execution'}</button>}{execution.orchestration_run_id && <Link className="button secondary" to={`/orchestrations/${execution.orchestration_run_id}`}>View orchestration</Link>}</section><Output value={execution.output_data || {}} /><Evidence rows={evidence} /></>}
  </>;
}

export function OrchestrationPage() {
  const source = usePatients(); const navigate = useNavigate(); const { user } = useAuth();
  const [patient, setPatient] = useState(''); const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const requestKey = useRef(null);
  async function run(event) { event.preventDefault(); setBusy(true); setError(''); requestKey.current ||= crypto.randomUUID(); try { const result = await agentService.orchestrate({ patient_id: patient, idempotency_key: requestKey.current }); requestKey.current = null; navigate(`/orchestrations/${result.id}`); } catch (err) { setError(getApiError(err)); } finally { setBusy(false); } }
  return <><PageHeader eyebrow="AGENTIC INTELLIGENCE" title="Patient orchestration" description="Run the six specialists in dependency order and retain their evidence for human review." /><Tabs /><Safety /><section className="panel agent-panel"><h2>Ordered workflow</h2><ol><li>Data Quality Agent reuses TrustGuard validation.</li><li>Trend Shift Agent describes eligible observations.</li><li>Feature Selection Agent identifies usable features.</li><li>Model Evaluation Agent checks the approved model and stored evaluation.</li><li>Explanation Agent retrieves supported prediction evidence.</li><li>Review Prioritization Agent suggests attention based on upstream findings.</li></ol><p>Missing ML prerequisites produce unavailable or skipped steps while the remaining evidence stays accessible.</p>{user.role !== 'CLINICAL_REVIEWER' && <p>Your role can run descriptive agents. A new prediction requires a Clinical Reviewer.</p>}<form className="agent-form" onSubmit={run}><PatientSelect source={source} value={patient} onChange={(value) => { setPatient(value); requestKey.current = null; }} disabled={busy} /><button className="button primary" disabled={busy || !patient}>{busy ? 'Running ordered workflow…' : 'Start orchestration'}</button></form></section>{error && <ErrorState message={error} />}</>;
}

export function OrchestrationHistoryPage() {
  const source = usePatients(); const [patient, setPatient] = useState(''); const [runs, setRuns] = useState([]); const [offset, setOffset] = useState(0); const [loading, setLoading] = useState(true); const [error, setError] = useState('');
  useEffect(() => { let live = true; setLoading(true); setError(''); agentService.orchestrations({ patient_id: patient || undefined, offset, limit: PAGE_SIZE }).then((rows) => { if (live) setRuns(rows); }).catch((err) => { if (live) setError(getApiError(err)); }).finally(() => { if (live) setLoading(false); }); return () => { live = false; }; }, [patient, offset]);
  return <><PageHeader eyebrow="AGENTIC INTELLIGENCE" title="Orchestration history" description="Previous workflows scoped to patients you can access." /><Tabs /><Safety /><section className="panel agent-panel"><PatientSelect source={source} value={patient} optional onChange={(value) => { setPatient(value); setOffset(0); }} />{error ? <ErrorState message={error} /> : loading ? <Spinner label="Loading orchestrations…" /> : !runs.length ? <p>No orchestration runs returned.</p> : <div className="agent-table-wrap"><table><thead><tr><th>Run ID</th><th>Patient</th><th>Started</th><th>Status</th><th>Completed</th><th>Skipped / unavailable</th><th>Failed</th><th>Details</th></tr></thead><tbody>{runs.map((run) => { const steps = run.summary.steps || []; return <tr key={run.id}><td><code>{run.id}</code></td><td>{run.patient_reference || run.patient_id}</td><td>{formatDate(run.started_at)}</td><td><Status value={run.status} /></td><td>{steps.filter((step) => ['COMPLETED', 'COMPLETED_WITH_LIMITATIONS'].includes(step.status)).length}</td><td>{steps.filter((step) => ['SKIPPED', 'UNAVAILABLE', 'INSUFFICIENT_DATA'].includes(step.status)).length}</td><td>{steps.filter((step) => ['FAILED', 'GATE_FAILED'].includes(step.status)).length}</td><td><Link to={`/orchestrations/${run.id}`}>View details</Link></td></tr>; })}</tbody></table></div>}<Pagination offset={offset} count={runs.length} busy={loading} setOffset={setOffset} /></section></>;
}

export function OrchestrationDetailPage() {
  const { id } = useParams(); const [run, setRun] = useState(null); const [evidence, setEvidence] = useState([]); const [error, setError] = useState('');
  useEffect(() => { let live = true; let timer; setRun(null); setError(''); async function load() { try { const [row, refs] = await Promise.all([agentService.orchestration(id), agentService.orchestrationEvidence(id)]); if (!live) return; setRun(row); setEvidence(refs); if (!terminal(row.status)) timer = setTimeout(load, 2000); } catch (err) { if (live) setError(getApiError(err)); } } void load(); return () => { live = false; clearTimeout(timer); }; }, [id]);
  return <><PageHeader eyebrow="AGENTIC INTELLIGENCE" title="Orchestration details" description="Actual ordered steps and their persisted outcomes." /><Tabs /><Safety />{error && <ErrorState message={error} />}{!run ? !error && <Spinner label="Loading orchestration…" /> : <><section className="panel agent-panel"><Status value={run.status} /><p>Run <code>{run.id}</code> · Workflow {run.workflow_version}</p><p>Started {formatDate(run.started_at)} · Duration <Duration value={run.duration_ms} /></p><Link className="button primary" to={`/care-workflow?patient=${run.patient_id}&orchestration=${run.id}`}>Request human review</Link>{run.decision && <><h2>Suggested review priority</h2><p>{run.decision.priority}</p><ul>{run.decision.rationale.map((text, index) => <li key={index}>{text}</li>)}</ul></>}{run.summary.preparation_warnings?.map((text) => <p role="alert" key={text}>{text}</p>)}{run.summary.error_type && <p role="alert">{run.summary.error_type} · {run.summary.message}</p>}</section><section className="panel agent-panel"><h2>Workflow steps</h2><ol className="agent-steps">{run.steps.map((step) => <li key={step.id}><strong>{step.code.replaceAll('_', ' ')}</strong><Status value={step.status} /><Duration value={step.duration_ms} />{step.reason && <p>{step.reason}</p>}{step.dependencies.length > 0 && <small>Requires {step.dependencies.join(', ')}</small>}{step.agent_execution_id && <Link to={`/agent-executions/${step.agent_execution_id}`}>View agent output and retry details</Link>}</li>)}</ol></section><Evidence rows={evidence} /></>}</>;
}
