import axios from 'axios';

const apiClient = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1', timeout: 20000, headers: { Accept: 'application/json' } });
let accessToken = null;
let unauthorizedHandler = null;
export const setAccessToken = (token) => { accessToken = token; };
export const setUnauthorizedHandler = (handler) => { unauthorizedHandler = handler; };
apiClient.interceptors.request.use((config) => { if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`; return config; });
apiClient.interceptors.response.use((response) => response, (error) => {
  if (error.response?.status === 401 && accessToken && unauthorizedHandler) unauthorizedHandler();
  return Promise.reject(error);
});
export function getApiError(error, fallback = 'The request could not be completed. Please try again.') {
  const status = error?.response?.status;
  if (!error?.response) return error?.code === 'ECONNABORTED' ? 'The server took too long to respond. Try again.' : 'Cannot reach PredictMed API. Check that the backend is running.';
  if (status >= 500) return 'The server could not complete the request. Please try again later.';
  const detail = error.response.data?.detail;
  if (detail && typeof detail.message === 'string' && detail.message.length < 240) return detail.message;
  if (typeof detail === 'string' && detail.length < 240) return detail;
  if (Array.isArray(detail)) return detail.map((item) => item.msg).filter(Boolean).join('; ') || fallback;
  return fallback;
}
export default apiClient;
