import apiClient from './apiClient.js';

export const trustGuardService = {
  scopes: () => apiClient.get('/trustguard/patient-scopes').then(({ data }) => data),
  validate: (patientId) => apiClient.post('/trustguard/validate', null, { params: patientId ? { patient_id: patientId } : {} }).then(({ data }) => data),
  runs: () => apiClient.get('/trustguard/runs').then(({ data }) => data),
  reports: () => apiClient.get('/trustguard/reports').then(({ data }) => data),
  issues: (statusFilter) => apiClient.get('/trustguard/issues', { params: statusFilter ? { status_filter: statusFilter } : {} }).then(({ data }) => data),
  quarantine: () => apiClient.get('/trustguard/quarantine').then(({ data }) => data),
  revalidate: (recordId) => apiClient.post(`/trustguard/quarantine/${recordId}/revalidate`).then(({ data }) => data),
  correct: (recordId, correction) => apiClient.post(`/trustguard/quarantine/${recordId}/correct`, correction).then(({ data }) => data),
};
