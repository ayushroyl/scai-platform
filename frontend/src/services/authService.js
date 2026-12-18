import api, { isForceDemoMode } from './api';

export async function loginRequest({ email, password }) {
  if (isForceDemoMode()) {
    return {
      token: 'demo-scai-token-' + Date.now(),
      user: {
        name: email.split('@')[0].replace(/[._-]/g, ' ').toUpperCase() || 'ADARSH',
        email,
        role: 'admin',
      },
      isMock: true,
    };
  }

  try {
    const form = new URLSearchParams();
    form.append('username', email.trim().toLowerCase());
    form.append('password', password);

    const response = await api.post('/auth/login', form, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    });
    const payload = response.data?.data ?? response.data;
    const accessToken = payload?.access_token || payload?.token;
    if (!accessToken) {
      throw new Error('Backend login response did not include an access token.');
    }

    let userInfo = payload.user;
    if (!userInfo) {
      try {
        const meRes = await api.get('/auth/me', {
          headers: { Authorization: `Bearer ${accessToken}` },
        });
        userInfo = meRes.data;
      } catch {
        userInfo = {
          username: email.trim().toLowerCase(),
          role: payload.role || 'operator',
        };
      }
    }
    return {
      token: accessToken,
      user: {
        id: userInfo.id,
        email: userInfo.username || email,
        name: (userInfo.username || email).split('@')[0].toUpperCase(),
        role: userInfo.role || payload.role || 'operator',
      },
      isMock: false,
    };
  } catch (err) {
    if (err.isNetworkError) {
      throw new Error(
        'Backend API is unreachable. Ensure the FastAPI server and Cloudflare Tunnel are running.'
      );
    }
    throw new Error(
      err.raw?.response?.data?.detail || err.message || 'Authentication failed'
    );
  }
}
