import apiClient from './apiClient.js';
export const monitoringService = {
  auditLogs: async (params = { offset: 0, limit: 8 }) => (await apiClient.get('/monitoring/audit-logs', { params })).data,
};
