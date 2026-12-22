import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { PageHeader } from '../components/common/PageHeader.jsx';
import { Field } from '../components/common/Field.jsx';
import { Spinner, ErrorState } from '../components/common/States.jsx';
import { monitoringService as service } from '../services/monitoringService.js';
import { mlService } from '../services/mlService.js';
import { getApiError } from '../services/apiClient.js';
import { formatDate } from '../utils/format.js';
import './workflow.css';

const display = (value) => value == null ? 'Unavailable' : typeof value === 'object' ? JSON.stringify(value) : String(value);
function Table({ columns, rows }) {
  if (!rows.length) return <p>No records available.</p>;
  return <div className="governance-table"><table><thead><tr>{columns.map(([key, label]) => <th key={key}>{label}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={row.id || i}>{columns.map(([key]) => <td key={key}>{display(row[key])}</td>)}</tr>)}</tbody></table></div>;
}
function Facts({ values }) { return <dl className="monitoring-facts">{Object.entries(values || {}).map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{display(value)}</dd></div>)}</dl>; }
export function MonitoringPage() {
  const { pathname } = useLocation();
  const mode = pathname.endsWith('/audit') ? 'audit' : pathname.endsWith('/models') ? 'models' : 'data';
  const [data, setData] = useState(null);
  const [datasets, setDatasets] = useState([]);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [busy, setBusy] = useState(false);
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState({});
  const [reference, setReference] = useState('');
  const [events, setEvents] = useState([]);
  const [eventOffset, setEventOffset] = useState(0);
  const [result, setResult] = useState(null);
  const selectedDataset = datasets.find((row) => row.id === reference);
  async function load() {
    setBusy(true); setError('');
    try {
      if (mode === 'audit') setData(await service.auditLogs({ ...filters, offset, limit: 25 }));
      else if (mode === 'data') setData(await service.data());
      else {
        const [summary, sources, history] = await Promise.all([service.models(), mlService.datasets(), service.driftEvents({ offset: eventOffset, limit: 25 })]);
        setData(summary); setDatasets(sources); setEvents(history);
      }
    } catch (err) { setError(getApiError(err)); }
    finally { setBusy(false); }
  }
  useEffect(() => { setData(null); setSuccess(''); setResult(null); void load(); }, [mode, filters, offset, eventOffset]);
  async function compare(event) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    setBusy(true); setError(''); setSuccess(''); setResult(null);
    try {
      const outcome = await service.drift({ dataset_version_id: reference, feature_name: form.get('feature'), alpha: Number(form.get('alpha')), ...(form.get('model') ? { model_version_id: form.get('model') } : {}) });
      setResult(outcome); setSuccess('Distribution comparison recorded.'); await load();
    } catch (err) { setError(getApiError(err)); }
    finally { setBusy(false); }
  }
  return <>
    <PageHeader title={mode === 'audit' ? 'Audit history' : mode === 'models' ? 'Model monitoring' : 'Data monitoring'} description={mode === 'audit' ? 'Recorded administrative and workflow events. These database logs are not tamper-proof.' : 'Measured summaries from persisted records. Missing prerequisites are shown explicitly.'} />
    {busy && <Spinner label="Loading monitoring records…" />}
    {error && <ErrorState message={error} onRetry={() => void load()} />}
    {success && <p role="status">{success}</p>}
    {mode === 'audit' && <section className="panel workflow-panel"><h2>Filter events</h2><form className="monitoring-filters" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); setOffset(0); setFilters(Object.fromEntries(Object.entries(values).filter(([, value]) => value))); }}>
      <Field label="Action" name="action" maxLength={100} /><Field label="Entity type" name="entity_type" maxLength={100} /><Field label="Actor ID" name="actor_id" /><Field label="Correlation ID" name="correlation_id" maxLength={100} /><Field label="Since (UTC)" name="since" type="datetime-local" /><Field label="Until (UTC)" name="until" type="datetime-local" /><button className="button primary" disabled={busy}>Apply filters</button>
    </form>{Array.isArray(data) && <><Table columns={['created_at', 'actor_name', 'actor_id', 'action', 'entity_type', 'entity_id', 'correlation_id', 'metadata'].map((key) => [key, key.replaceAll('_', ' ')])} rows={data.map((row) => ({ ...row, created_at: formatDate(row.created_at) }))} /><div className="workflow-pager"><button className="button secondary" disabled={busy || !offset} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous events</button><span>Page {offset / 25 + 1}</span><button className="button secondary" disabled={busy || data.length < 25} onClick={() => setOffset(offset + 25)}>Next events</button></div></>}</section>}
    {mode === 'data' && data && <>
      <section className="panel workflow-panel"><h2>Data availability · {data.status}</h2><Facts values={data.patients} /><h3>Laboratory observations</h3><Facts values={{ total_observations: data.laboratory_data.total_observations, missing_required_analyte_status: data.laboratory_data.missing_required_analyte_status, unit_validation_failures_recorded: data.laboratory_data.unit_validation_failures_recorded }} />
        <Table columns={['test', 'missing_patients', 'denominator', 'rate'].map((key) => [key, key.replaceAll('_', ' ')])} rows={Object.entries(data.laboratory_data.missing_required_analyte_rates || {}).map(([test, values]) => ({ test, ...values }))} /><h3>Freshness</h3><Facts values={data.freshness} /></section>
      <section className="panel workflow-panel"><h2>Validation quality trends</h2><Table columns={['started_at', 'scope', 'validation_status', 'records_checked', 'issues_found', 'quality_score', 'freshness_status'].map((key) => [key, key.replaceAll('_', ' ')])} rows={data.data_quality_trends} /><h2>Latest feature distributions</h2><Table columns={['feature', 'n', 'missing_or_unavailable', 'minimum', 'mean', 'maximum'].map((key) => [key, key.replaceAll('_', ' ')])} rows={Object.entries(data.latest_feature_distributions).map(([feature, values]) => ({ feature, ...values }))} /><p>{data.feature_distribution_comparison}</p></section>
    </>}
    {mode === 'models' && data && <>
      <section className="panel workflow-panel"><h2>Model availability · {data.status}</h2><Table columns={['id', 'algorithm', 'version', 'status', 'dataset_version_id', 'created_at'].map((key) => [key, key.replaceAll('_', ' ')])} rows={data.model_versions} /><h3>Stored evaluations</h3><Table columns={['id', 'model_version_id', 'metrics', 'split_config', 'created_at'].map((key) => [key, key.replaceAll('_', ' ')])} rows={data.evaluation_history} /><h3>Prediction distribution</h3><Facts values={data.prediction_distribution} /><h3>Calibration · {data.calibration_monitoring.status}</h3><p>{data.calibration_monitoring.reason}</p><Table columns={['model_version_id', 'metrics', 'created_at'].map((key) => [key, key.replaceAll('_', ' ')])} rows={data.calibration_monitoring.evaluations} /><h3>Subgroup evaluation · {data.subgroup_evaluation.status}</h3><Table columns={['model_version_id', 'status', 'groups'].map((key) => [key, key])} rows={data.subgroup_evaluation.evaluations} /><p>{data.degradation_claim}</p></section>
      <section className="panel workflow-panel"><h2>Manual feature distribution comparison</h2><p>This compares one mapped reference column against latest stored patient features. At least five finite values are required on each side. A shift does not establish degradation or clinical impact. Small samples limit power; repeated comparisons are not adjusted for multiple testing. Continuous production monitoring is not configured.</p>
        {!datasets.length ? <p>No dataset references. Import and configure a dataset first.</p> : <form onSubmit={compare}>
          <Field as="select" label="Reference dataset" required value={reference} onChange={(event) => setReference(event.target.value)}><option value="">Choose reference</option>{datasets.map((row) => <option key={row.id} value={row.id}>{row.name} · {row.version}</option>)}</Field>
          <Field as="select" label="Mapped feature" name="feature" required key={reference}><option value="">Choose feature</option>{Object.keys(selectedDataset?.config?.feature_mapping || {}).map((name) => <option key={name}>{name}</option>)}</Field>
          <Field label="Significance level" name="alpha" type="number" min={0.001} max={0.999} step={0.001} defaultValue={0.05} required />
          <Field as="select" label="Model context (optional)" name="model"><option value="">No model context</option>{data.model_versions.map((row) => <option key={row.id} value={row.id}>{row.algorithm} · {row.version}</option>)}</Field><button className="button primary" disabled={busy}>Compare distribution</button>
        </form>}{result && <Facts values={result} />}<h3>Comparison history</h3><Table columns={['created_at', 'feature_name', 'status', 'reference_count', 'current_count', 'statistic', 'p_value', 'details'].map((key) => [key, key.replaceAll('_', ' ')])} rows={events} /><div className="workflow-pager"><button className="button secondary" disabled={busy || !eventOffset} onClick={() => setEventOffset(Math.max(0, eventOffset - 25))}>Previous comparisons</button><span>Page {eventOffset / 25 + 1}</span><button className="button secondary" disabled={busy || events.length < 25} onClick={() => setEventOffset(eventOffset + 25)}>Next comparisons</button></div></section>
    </>}
  </>;
}
