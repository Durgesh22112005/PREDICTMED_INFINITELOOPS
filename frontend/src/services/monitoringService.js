import apiClient from './apiClient.js';
export const monitoringService = {
  data: async () => (await apiClient.get('/monitoring/data')).data,
  models: async () => (await apiClient.get('/monitoring/models')).data,
  drift: async (request) => (await apiClient.post('/monitoring/drift-check', request)).data,
  driftEvents: async (params) => (await apiClient.get('/monitoring/drift-events', { params })).data,
  auditLogs: async (params = { offset: 0, limit: 8 }) => (await apiClient.get('/monitoring/audit-logs', { params })).data,
};
