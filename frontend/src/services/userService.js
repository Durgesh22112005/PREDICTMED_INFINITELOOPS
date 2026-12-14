import apiClient from './apiClient.js';
export const userService = {
  list: async (offset = 0, limit = 50) => (await apiClient.get('/users', { params: { offset, limit } })).data,
  get: async (id) => (await apiClient.get(`/users/${id}`)).data,
  create: async (details) => (await apiClient.post('/users', details)).data,
  updateRole: async (id, role) => (await apiClient.patch(`/users/${id}/role`, { role })).data,
  updateStatus: async (id, is_active) => (await apiClient.patch(`/users/${id}/status`, { is_active })).data,
};
