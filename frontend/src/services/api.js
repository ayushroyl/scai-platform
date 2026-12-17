import axios from 'axios';

export const DEFAULT_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';

export function getApiBaseUrl() {
  return localStorage.getItem('scai_api_base_url') || DEFAULT_API_BASE_URL;
}

export function setApiBaseUrl(url) {
  if (url && url.trim()) {
    localStorage.setItem('scai_api_base_url', url.trim());
  } else {
    localStorage.removeItem('scai_api_base_url');
  }
}

export function isForceDemoMode() {
  return localStorage.getItem('scai_demo_mode') === 'true';
}

export function setForceDemoMode(enabled) {
  localStorage.setItem('scai_demo_mode', enabled ? 'true' : 'false');
}

const api = axios.create({
  baseURL: getApiBaseUrl(),
  timeout: 5000,
  headers: {
    'Content-Type': 'application/json',
  },
});

api.interceptors.request.use(
  (config) => {
    config.baseURL = getApiBaseUrl();
    const token = localStorage.getItem('scai_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const normalized = {
      status: error.response?.status || 0,
      message:
        error.response?.data?.message ||
        error.message ||
        'Network error communicating with backend API',
      isNetworkError: !error.response,
      raw: error,
    };
    if (normalized.status === 401) {
      localStorage.removeItem('scai_token');
    }
    return Promise.reject(normalized);
  }
);

/**
 * Executes a live backend API call and falls back cleanly to mock data
 * only when the backend endpoint is unavailable or demo mode is enabled.
 * Always surfaces `isMock` so the UI never misrepresents mock data as live.
 */
export async function executeWithFallback(apiRequestFn, mockFallbackFn) {
  if (isForceDemoMode()) {
    return {
      data: mockFallbackFn(),
      isMock: true,
      source: 'demo',
      message: 'Demo mode enabled in settings',
    };
  }

  try {
    const response = await apiRequestFn();
    return {
      data: response.data?.data ?? response.data,
      isMock: false,
      source: 'api',
      message: 'Live API response',
    };
  } catch (err) {
    return {
      data: mockFallbackFn(),
      isMock: true,
      source: 'demo-fallback',
      message: err.isNetworkError
        ? 'Backend API unreachable — displaying clearly marked demo data'
        : `Endpoint returned ${err.status || 'error'} — displaying clearly marked demo data`,
    };
  }
}

export async function testBackendConnection() {
  const baseUrl = getApiBaseUrl();
  try {
    const response = await api.get('/health', { timeout: 3000 });
    return {
      connected: true,
      baseUrl,
      status: response.status,
      details: response.data,
    };
  } catch (err) {
    return {
      connected: false,
      baseUrl,
      status: err.status || 0,
      details: err.message,
    };
  }
}

export default api;
