import api, { isForceDemoMode } from './api';

export async function loginRequest({ email, password }) {
  if (!isForceDemoMode()) {
    try {
      const response = await api.post('/auth/login', { email, password });
      const payload = response.data?.data ?? response.data;
      if (payload?.token) {
        return {
          token: payload.token,
          user: payload.user || { email, name: email.split('@')[0], role: 'Operator' },
          isMock: false,
        };
      }
    } catch (err) {
      // Only fall back to demo mode if the backend is unreachable or endpoint does not exist (404)
      if (!err.isNetworkError && err.status !== 404) {
        throw new Error(err.message || 'Authentication failed');
      }
    }
  }

  // Clearly identified Demo Mode fallback when auth API is unavailable
  return {
    token: 'demo-scai-token-' + Date.now(),
    user: {
      name: email.split('@')[0].replace(/[._-]/g, ' ').toUpperCase() || 'ADARSH',
      email,
      role: 'Supply Chain Operations Lead (Demo)',
    },
    isMock: true,
  };
}
