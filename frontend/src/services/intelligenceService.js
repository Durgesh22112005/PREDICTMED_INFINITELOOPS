import apiClient from './apiClient.js';

export const intelligenceService = {
  history: (patientId) => apiClient.get(`/intelligence/patients/${patientId}/predictions`).then(({ data }) => data),
  timeline: (patientId) => apiClient.get(`/intelligence/patients/${patientId}/timeline`).then(({ data }) => data),
  features: (patientId) => apiClient.post(`/intelligence/patients/${patientId}/features`).then(({ data }) => data),
  predict: (patientId) => apiClient.post('/ml/predictions', { patient_id: patientId }).then(({ data }) => data),
  prediction: (predictionId) => apiClient.get(`/ml/predictions/${predictionId}`).then(({ data }) => data),
  explanation: (predictionId) => apiClient.get(`/ml/predictions/${predictionId}/explanation`, { timeout: 120000 }).then(({ data }) => data),
};
