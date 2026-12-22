import { useState } from 'react';
import { Field } from '../../components/common/Field.jsx';
import { patientService } from '../../services/patientService.js';
import { getApiError } from '../../services/apiClient.js';

export function PatientDetailsForm({ patient, role, onSaved }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return <details className="panel workflow-panel"><summary>Update patient details</summary>
    <p>Age and sex can be maintained by the care team. CKD stage requires a Clinical Reviewer.</p>
    <form onSubmit={async (event) => {
      event.preventDefault(); const form = new FormData(event.currentTarget);
      const changes = { age: Number(form.get('age')), sex: String(form.get('sex')).trim(), ...(role === 'CLINICAL_REVIEWER' ? { ckd_stage: String(form.get('ckd_stage')).trim() || null } : {}) };
      setBusy(true); setError('');
      try { await patientService.update(patient.id, changes); await onSaved(); } catch (err) { setError(getApiError(err)); } finally { setBusy(false); }
    }}>
      <Field label="Age" name="age" type="number" min={0} max={130} required defaultValue={patient.age} />
      <Field label="Sex" name="sex" required maxLength={30} defaultValue={patient.sex} />
      {role === 'CLINICAL_REVIEWER' && <Field label="CKD stage" name="ckd_stage" maxLength={10} defaultValue={patient.ckd_stage || ''} />}
      {error && <p role="alert">{error}</p>}<button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save patient details'}</button>
    </form>
  </details>;
}
