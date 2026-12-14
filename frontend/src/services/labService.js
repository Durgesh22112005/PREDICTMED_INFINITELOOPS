import apiClient from './apiClient.js';
export const labService = {
  forPatient: async (id, params) => (await apiClient.get(`/lab-results/patient/${id}`, { params })).data,
  get: async (id) => (await apiClient.get(`/lab-results/${id}`)).data,
  create: async (details) => (await apiClient.post('/lab-results', details)).data,
  upload: async (file, onUploadProgress) => { const form = new FormData(); form.append('file', file); return (await apiClient.post('/lab-results/ingest/csv', form, { onUploadProgress })).data; },
  batches: async (params) => (await apiClient.get('/lab-results/ingestion-batches', { params })).data,
  batch: async (id) => (await apiClient.get(`/lab-results/ingestion-batches/${id}`)).data,
};
