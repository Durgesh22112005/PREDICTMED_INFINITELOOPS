import apiClient from './apiClient.js';

export const mlService = {
  datasets: () => apiClient.get('/ml/datasets').then(({ data }) => data),
  createDataset: (dataset) => apiClient.post('/ml/datasets', dataset).then(({ data }) => data),
  importDataset: (formData) => apiClient.post('/ml/datasets/import', formData).then(({ data }) => data),
  train: (request) => apiClient.post('/ml/train', request).then(({ data }) => data),
  models: () => apiClient.get('/ml/models').then(({ data }) => data),
  evaluations: () => apiClient.get('/ml/evaluations').then(({ data }) => data),
  modelExplanation: (modelId) => apiClient.get(`/ml/models/${modelId}/explanation`, { timeout: 120000 }).then(({ data }) => data),
};
