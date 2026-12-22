import api from './apiClient.js';

export const agentService = {
  definitions: () => api.get('/agents').then(({ data }) => data),
  execute: (code, request) => api.post(`/agents/${code}/execute`, request, { timeout: 120000 }).then(({ data }) => data),
  history: (code, params) => api.get(`/agents/${code}/history`, { params }).then(({ data }) => data),
  execution: (id) => api.get(`/agent-executions/${id}`).then(({ data }) => data),
  executionEvidence: (id) => api.get(`/agent-executions/${id}/evidence`).then(({ data }) => data),
  retry: (id) => api.post(`/agent-executions/${id}/retry`, null, { timeout: 120000 }).then(({ data }) => data),
  orchestrate: (request) => api.post('/orchestrations', request, { timeout: 120000 }).then(({ data }) => data),
  orchestrations: (params) => api.get('/orchestrations', { params }).then(({ data }) => data),
  orchestration: (id) => api.get(`/orchestrations/${id}`).then(({ data }) => data),
  orchestrationEvidence: (id) => api.get(`/orchestrations/${id}/evidence`).then(({ data }) => data),
};
