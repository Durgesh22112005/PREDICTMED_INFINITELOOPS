import './workflow.css';
import { useEffect, useState } from 'react';
import api, { getApiError } from '../services/apiClient.js';
import { useAuth } from '../context/AuthContext.jsx';
import { PageHeader } from '../components/common/PageHeader.jsx';
import { Field } from '../components/common/Field.jsx';

export function ModelApprovalPage() {
  const { user } = useAuth();
  const [models, setModels] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() { setModels((await api.get('/ml/model-approval')).data); }
  useEffect(() => { load().catch((err) => setError(getApiError(err))); }, []);
  async function change(operation) { setBusy(true); setError(''); try { await operation(); await load(); } catch (err) { setError(getApiError(err)); } finally { setBusy(false); } }
  return <><PageHeader title="Model approval" description="A Clinical Reviewer selects the model used for new patient predictions after reviewing its outcome, horizon, features and evaluation. Approval records a workflow decision and does not establish clinical validity." />
    {error && <p className="form-error" role="alert">{error}</p>}
    {!models.length && <section className="panel workflow-panel"><p>No trained models are awaiting review. Import and train a documented dataset first.</p></section>}
    {models.map((model) => <section key={model.id} className="panel workflow-panel"><h2>{model.algorithm} · {model.active ? 'Active approved model' : 'Inactive'}</h2><p>Model {model.id}</p><p>Outcome {model.outcome || 'Unavailable'} · Horizon {model.horizon_days || 'Unavailable'} days · Feature version {model.feature_version || 'Unavailable'}</p><details><summary>Evaluation metrics</summary><pre className="phase2-json">{JSON.stringify(model.metrics, null, 2)}</pre></details>
      {user.role === 'CLINICAL_REVIEWER' && !model.active && <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void change(() => api.post('/ml/model-approval', { model_version_id: model.id, note: form.get('note') })); }}><Field as="textarea" label="Model review justification" name="note" required minLength={10} maxLength={2000} /><p>Activating this model replaces the current model for future patient predictions.</p><button className="button primary" disabled={busy}>Approve and activate model</button></form>}
      {model.active && ['ADMIN', 'CLINICAL_REVIEWER'].includes(user.role) && <button className="button secondary" disabled={busy} onClick={() => void change(() => api.delete('/ml/model-approval'))}>Revoke model activation</button>}
    </section>)}
  </>;
}
