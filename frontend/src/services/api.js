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
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
    'ngrok-skip-browser-warning': 'true',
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
    const detail = error.response?.data?.detail;
    const normalized = {
      status: error.response?.status || 0,
      message:
        (typeof detail === 'string' ? detail : null) ||
        error.response?.data?.message ||
        error.message ||
        'Network error communicating with backend API',
      isNetworkError: !error.response,
      response: error.response,
      raw: error,
    };
    if (normalized.status === 401) {
      localStorage.removeItem('scai_token');
    }
    return Promise.reject(normalized);
  }
);

/**
 * Executes a live backend API call.
 * Only returns mock data when the user explicitly enables Force Demo Mode in Settings.
 * Real backend connectivity or HTTP errors are propagated instead of silently falling back.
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

  const response = await apiRequestFn();
  return {
    data: response.data?.data ?? response.data,
    isMock: false,
    source: 'api',
    message: 'Live API response',
  };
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
