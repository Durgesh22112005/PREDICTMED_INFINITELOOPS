import apiClient from './apiClient.js';
export const patientService = {
  list: async (params) => (await apiClient.get('/patients', { params })).data,
  searchReference: async (patient_reference) => (await apiClient.get('/patients/search', { params: { patient_reference } })).data,
  get: async (id) => (await apiClient.get(`/patients/${id}`)).data,
  history: async (id) => (await apiClient.get(`/patients/${id}/history`)).data,
  create: async (details) => (await apiClient.post('/patients', details)).data,
  update: async (id, details) => (await apiClient.patch(`/patients/${id}`, details)).data,
  addDiagnosis: async (id, details) => (await apiClient.post(`/patients/${id}/diagnoses`, details)).data,
  assignments: async (id) => (await apiClient.get(`/patients/${id}/assignments`)).data,
  assign: async (id, user_id) => (await apiClient.post(`/patients/${id}/assignments`, { user_id })).data,
  revokeAssignment: async (id, user_id) => apiClient.delete(`/patients/${id}/assignments/${user_id}`),
};
