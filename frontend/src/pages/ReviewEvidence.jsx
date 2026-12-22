import { formatDate } from '../utils/format.js';

export function ReviewEvidence({ evidence }) {
  return <details><summary>Review source evidence</summary>
    <h4>Laboratory timeline</h4><p>Source history may include quarantined observations. Check TrustGuard issues before interpreting values.</p>
    {!evidence.timeline?.length && <p>No laboratory observations available.</p>}
    {evidence.timeline?.map((row) => <p key={row.id}>{row.test_name}: {row.value} {row.unit} | {formatDate(row.observed_at)} | {row.source} | Evidence {row.id}</p>)}
    <h4>TrustGuard</h4><p>{evidence.trustguard?.run?.validation_status || 'No validation run available'} | Quality {evidence.trustguard?.run?.data_quality_score ?? 'unavailable'}</p>
    {evidence.trustguard?.issues?.map((row) => <p key={row.id}>{row.severity} | {row.code} | {row.message} | {row.status}</p>)}
    <p>{evidence.trustguard?.quarantine?.length || 0} quarantine records in retrieved evidence.</p>
    <h4>Stored features</h4>{!evidence.features?.length && <p>No stored features available.</p>}
    {evidence.features?.map((row) => <p key={row.id}>{row.feature_name}: {row.value ?? 'unavailable'} | {row.status} | {formatDate(row.calculated_at)}</p>)}
    <h4>Prediction and explanation</h4><p>{evidence.prediction?.status || 'No linked prediction. Human review remains available.'} | Explanation {evidence.prediction?.explanation?.status || 'unavailable'}</p>
    <h4>Orchestration evidence</h4><p>{evidence.orchestration?.status || 'No linked orchestration'}</p>
    {evidence.orchestration?.steps?.map((row) => <p key={row.code}>{row.code} | {row.status} | {row.reason}</p>)}
    <details><summary>Full evidence and source references</summary><pre className="phase2-json">{JSON.stringify(evidence, null, 2)}</pre></details>
  </details>;
}
