import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Database, FileUp, Play, ShieldCheck } from 'lucide-react';
import { EmptyState, ErrorState, Spinner } from '../../components/common/States.jsx';
import { Field } from '../../components/common/Field.jsx';
import { PageHeader } from '../../components/common/PageHeader.jsx';
import { useToast } from '../../context/ToastContext.jsx';
import { useAuth } from '../../context/AuthContext.jsx';
import { getApiError } from '../../services/apiClient.js';
import { mlService } from '../../services/mlService.js';
import { formatDate } from '../../utils/format.js';
import './intelligence-workspaces.css';

const tabs = [['/ml/datasets', 'Datasets'], ['/ml/training', 'Model training'], ['/ml/models', 'Model registry'], ['/ml/evaluations', 'Evaluations']];
const asJson = (value) => JSON.stringify(value ?? {}, null, 2);

export function MlWorkspacePage() {
  const { pathname } = useLocation();
  const section = pathname.split('/').at(-1);
  const { user } = useAuth();
  const notify = useToast();
  const [datasets, setDatasets] = useState([]);
  const [models, setModels] = useState([]);
  const [evaluations, setEvaluations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [datasetResult, setDatasetResult] = useState(null);
  const [trainingResult, setTrainingResult] = useState(null);
  const [explanations, setExplanations] = useState({});

  async function load() {
    setLoading(true); setError('');
    try {
      if (section === 'datasets' || section === 'training') setDatasets(await mlService.datasets());
      if (section === 'models') setModels(await mlService.models());
      if (section === 'evaluations') {
        const [evaluationRows, modelRows] = await Promise.all([mlService.evaluations(), mlService.models()]);
        setEvaluations(evaluationRows); setModels(modelRows);
      }
    } catch (err) { setError(getApiError(err)); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, [section]);

  async function importDataset(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const mapping = String(form.get('feature_mapping') || '').trim();
    try {
      const parsed = JSON.parse(mapping);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object' || Object.keys(parsed).length === 0) throw new Error('Map at least one feature name to a CSV column using a JSON object.');
      form.set('feature_mapping', JSON.stringify(parsed));
    } catch (err) { notify(err instanceof SyntaxError ? 'Feature mapping must be valid JSON, for example {"egfr_latest":"egfr"}.' : err.message, 'error'); return; }
    setBusy(true); setDatasetResult(null);
    try { const result = await mlService.importDataset(form); setDatasetResult(result); notify('Dataset imported and checked by the backend.'); await load(); }
    catch (err) { notify(getApiError(err), 'error'); }
    finally { setBusy(false); }
  }

  async function createMetadata(event) {
    event.preventDefault(); const formElement = event.currentTarget; const data = new FormData(formElement);
    setBusy(true);
    try {
      await mlService.createDataset({ name: data.get('name'), version: data.get('version'), label_definition: data.get('label_definition') || null,
        horizon_days: data.get('horizon_days') ? Number(data.get('horizon_days')) : null,
        label_verification_status: data.get('label_verification_status') || 'unverified' });
      notify('Dataset metadata created.'); formElement.reset(); await load();
    } catch (err) { notify(getApiError(err), 'error'); }
    finally { setBusy(false); }
  }

  async function train(event) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    const request = { algorithm: form.get('algorithm') };
    if (form.get('dataset_version_id')) request.dataset_version_id = form.get('dataset_version_id');
    setBusy(true); setTrainingResult(null);
    try { setTrainingResult(await mlService.train(request)); }
    catch (err) { notify(getApiError(err), 'error'); }
    finally { setBusy(false); }
  }

  async function loadModelExplanation(modelId) {
    setExplanations((items) => ({ ...items, [modelId]: { loading: true } }));
    try { const result = await mlService.modelExplanation(modelId); setExplanations((items) => ({ ...items, [modelId]: { result } })); }
    catch (err) { setExplanations((items) => ({ ...items, [modelId]: { error: getApiError(err) } })); }
  }

  const page = {
    datasets: ['Datasets', 'Inspect dataset metadata or import a CSV with explicit feature, label, horizon, and split information.'],
    training: ['Model training', 'Train only from backend-approved, verified labels and the supported model algorithms.'],
    models: ['Model registry', 'Review persisted model versions and request global explanations when available.'],
    evaluations: ['Model evaluations', 'Review metrics returned by the backend. Metrics alone do not establish clinical validity.'],
  }[section] || ['ML Intelligence', 'Model and dataset operations returned by PredictMed.'];

  return <>
    <PageHeader eyebrow="ML INTELLIGENCE" title={page[0]} description={page[1]} />
    <nav className="phase2-tabs" aria-label="ML intelligence pages">{tabs.map(([to, label]) => <Link className={pathname === to ? 'active' : ''} key={to} to={to}>{label}</Link>)}</nav>
    {error && <ErrorState message={error} onRetry={load} />}
    {loading ? <Spinner label="Loading ML workspace…" /> : <>
      {section === 'datasets' && <>
        <section className="panel phase2-section"><div className="panel-heading"><div><div className="eyebrow">DATASET MANAGEMENT</div><h2>Import dataset CSV</h2></div><FileUp size={19} /></div>
          <p>Imports are stored by the backend with a quality report. Training readiness requires valid mapped data, a group/time split column, a documented outcome, and verified labels.</p>
          <form className="phase2-form" onSubmit={importDataset}>
            <div className="phase2-form-grid"><Field label="CSV file" name="file" type="file" required accept=".csv,text/csv" />
              <Field label="Dataset name" name="name" required maxLength={150} /><Field label="Version" name="version" required maxLength={40} />
              <Field label="Target label column" name="target_label" required /><Field label="Outcome definition" name="label_definition" required maxLength={2000} />
              <Field label="Prediction horizon (days)" name="horizon_days" type="number" required min="1" max="3650" />
              <Field as="select" label="Label verification" name="label_verification_status"><option value="unverified">Unverified</option><option value="verified">Verified</option></Field>
              <Field label="Patient group column (recommended)" name="patient_group_column" hint="Used for leakage-aware splitting when present." />
              <Field label="Time column (alternative split)" name="time_column" /><Field label="Subgroup column (optional)" name="subgroup_column" />
              <Field label="Feature mapping (JSON)" name="feature_mapping" as="textarea" required rows={3} placeholder={'{"egfr_latest":"egfr_column","creatinine_latest":"creatinine_column"}'} hint="Map backend feature names to numeric CSV columns." />
            </div>
            <div className="phase2-warning"><ShieldCheck size={17} /><span>Use pseudonymized data. Synthetic demonstration labels are not clinical evidence. Never mark labels verified unless their meaning and provenance have been reviewed.</span></div>
            <button className="button primary" disabled={busy}>{busy ? 'Importing…' : 'Import and validate dataset'}</button>
          </form>
          {datasetResult && <div className="phase2-result"><div className="phase2-record-head"><div><div className="eyebrow">IMPORT RESULT</div><h3>{datasetResult.name} · {datasetResult.version}</h3></div><Status value={datasetResult.status} /></div><p>Label verification: {datasetResult.label_verification_status}</p><h4>Backend quality report</h4><Json value={datasetResult.quality_report} /></div>}
        </section>
        <section className="panel phase2-section"><div className="panel-heading"><div><div className="eyebrow">METADATA ONLY</div><h2>Create dataset record</h2></div><Database size={19} /></div><p>Creates a dataset metadata entry without uploading a file. It remains unconfigured for training unless required source data and verified label details are available.</p>
          <form className="phase2-form" onSubmit={createMetadata}><div className="phase2-form-grid"><Field label="Dataset name" name="name" required maxLength={150} /><Field label="Version" name="version" required maxLength={40} /><Field label="Outcome definition" name="label_definition" maxLength={2000} /><Field label="Horizon (days)" name="horizon_days" type="number" min="1" max="3650" /><Field as="select" label="Label verification" name="label_verification_status"><option value="unverified">Unverified</option><option value="verified">Verified</option></Field></div><button className="button secondary" disabled={busy}>Create metadata</button></form>
        </section>
        <section className="panel phase2-section"><div className="panel-heading"><h2>Registered datasets</h2><span>{datasets.length} returned</span></div><DatasetTable datasets={datasets} /></section>
      </>}
      {section === 'training' && <section className="panel phase2-section"><div className="panel-heading"><div><div className="eyebrow">SUPPORTED BACKEND ALGORITHMS</div><h2>Train or compare models</h2></div><Play size={18} /></div>
        <p>The backend accepts Logistic Regression, Random Forest, or comparison. Training requires a documented, verified labeled dataset; no training result is inferred in the UI.</p>
        <form className="phase2-form phase2-train-form" onSubmit={train}><Field as="select" label="Dataset version" name="dataset_version_id"><option value="">No dataset selected</option>{datasets.map((item) => <option key={item.id} value={item.id}>{item.name} · v{item.version} · {item.status} · {item.label_verification_status}</option>)}</Field><Field as="select" label="Algorithm" name="algorithm"><option value="logistic_regression">Logistic Regression</option><option value="random_forest">Random Forest</option><option value="compare">Compare supported algorithms</option></Field><button className="button primary" disabled={busy}>{busy ? 'Submitting…' : 'Submit training request'}</button></form>
        {!datasets.some((item) => item.status === 'configured' && item.label_verification_status === 'verified') && <div className="phase2-warning"><ShieldCheck size={17} /><span>No verified, configured dataset is currently listed. The backend may report DATASET_NOT_CONFIGURED; this workspace will display that response without creating a prediction.</span></div>}
        {trainingResult && <div className="phase2-result"><div className="phase2-record-head"><div><div className="eyebrow">BACKEND TRAINING RESPONSE</div><h3>{trainingResult.status}</h3></div><Status value={trainingResult.model_status || trainingResult.status} /></div>{trainingResult.reason && <p>{trainingResult.reason}</p>}<Json value={trainingResult} /></div>}
      </section>}
      {section === 'models' && <section className="panel phase2-section"><div className="panel-heading"><h2>Registered model versions</h2><span>{models.length} returned</span></div>
        {!models.length ? <EmptyState title="No model versions returned" text="Model records appear after a training request is persisted by the backend." /> : <div className="phase2-record-list">{models.map((model) => <article className="phase2-record-card panel" key={model.id}><div className="phase2-record-head"><div><div className="eyebrow">MODEL VERSION</div><h3>{model.algorithm} · {model.version}</h3><p>{model.id} · created {formatDate(model.created_at)}</p></div><Status value={model.status} /></div><details><summary>Backend metadata</summary><Json value={model.metadata} /></details><button className="button secondary small" onClick={() => void loadModelExplanation(model.id)}>Load global explanation</button>{explanations[model.id]?.loading && <Spinner label="Loading model explanation…" />}{explanations[model.id]?.error && <p className="form-error">{explanations[model.id].error}</p>}{explanations[model.id]?.result && <div className="phase2-result"><Status value={explanations[model.id].result.status} />{explanations[model.id].result.reason && <p>{explanations[model.id].result.reason}</p>}<Json value={explanations[model.id].result} /></div>}</article>)}</div>}
      </section>}
      {section === 'evaluations' && <section className="panel phase2-section"><div className="panel-heading"><h2>Held-out evaluation results</h2><span>{evaluations.length} returned</span></div>
        {!evaluations.length ? <EmptyState title="No evaluations returned" text="The backend has not returned persisted model evaluations." /> : <div className="phase2-record-list">{evaluations.map((evaluation) => <article className="panel phase2-record-card" key={evaluation.id}><div className="phase2-record-head"><div><div className="eyebrow">MODEL EVALUATION</div><h3>Model {evaluation.model_version_id}</h3><p>{formatDate(evaluation.created_at)}</p></div></div><div className="phase2-evaluation-grid">{Object.entries(evaluation.metrics || {}).map(([key, value]) => <div className="phase2-evaluation-item" key={key}><strong>{key.replaceAll('_', ' ')}</strong>{typeof value === 'number' || typeof value === 'string' ? <span>{String(value)}</span> : <details><summary>Inspect returned values</summary><Json value={value} /></details>}</div>)}</div><details><summary>Split configuration</summary><Json value={evaluation.split_config} /></details></article>)}</div>}
        <p className="phase2-note">Technical evaluation metrics do not establish clinical safety, validity, or fitness for clinical use.</p>
      </section>}
      <div className="phase2-inline-link">Patient-level prediction and explanation are available only in an authorized patient workspace. {['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'].includes(user.role) && <Link to="/patients">Open patient records</Link>}{user.role === 'DATA_ANALYST' && ' The backend does not grant this role access to identifiable patient records.'}</div>
    </>}
  </>;
}

function DatasetTable({ datasets }) {
  if (!datasets.length) return <EmptyState title="No datasets returned" text="Import a dataset or create a metadata record to see backend dataset entries here." />;
  return <div className="phase2-table-wrap"><table className="phase2-table"><thead><tr><th>Name</th><th>Version</th><th>Status</th><th>Label status</th><th>Horizon</th><th>Created</th><th>Configuration</th></tr></thead><tbody>{datasets.map((item) => <tr key={item.id}><td><strong>{item.name}</strong><small>{item.id}</small></td><td>{item.version}</td><td><Status value={item.status} /></td><td>{item.label_verification_status}</td><td>{item.horizon_days == null ? '—' : `${item.horizon_days} days`}</td><td>{formatDate(item.created_at)}</td><td><details><summary>Inspect</summary><Json value={{ config: item.config, label_definition: item.label_definition }} /></details></td></tr>)}</tbody></table></div>;
}

function Status({ value }) { return <span className={`phase2-status status-${String(value || 'unknown').toLowerCase().replaceAll(/[^a-z0-9]+/g, '-')}`}>{value || 'Unknown'}</span>; }
function Json({ value }) { return <pre className="phase2-json">{asJson(value)}</pre>; }
