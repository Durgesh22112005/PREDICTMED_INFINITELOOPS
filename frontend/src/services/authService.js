import apiClient from './apiClient.js';
export const authService = {
  login: async (credentials) => (await apiClient.post('/auth/login', credentials)).data,
  register: async (details) => (await apiClient.post('/auth/register', details)).data,
  me: async () => (await apiClient.get('/auth/me')).data,
  updateProfile: async (details) => (await apiClient.patch('/users/me', details)).data,
  logout: () => apiClient.post('/auth/logout'),
};
