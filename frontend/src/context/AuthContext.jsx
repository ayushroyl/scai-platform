import { createContext, useContext, useState } from 'react';
import { loginRequest } from '../services/authService';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem('scai_user');
    return saved ? JSON.parse(saved) : null;
  });
  const [token, setToken] = useState(() => localStorage.getItem('scai_token'));
  const [isDemoSession, setIsDemoSession] = useState(
    () => localStorage.getItem('scai_auth_demo') === 'true'
  );

  async function login(credentials) {
    const result = await loginRequest(credentials);
    localStorage.setItem('scai_token', result.token);
    localStorage.setItem('scai_user', JSON.stringify(result.user));
    localStorage.setItem('scai_auth_demo', result.isMock ? 'true' : 'false');
    setToken(result.token);
    setUser(result.user);
    setIsDemoSession(result.isMock);
    return result;
  }

  function logout() {
    localStorage.removeItem('scai_token');
    localStorage.removeItem('scai_user');
    localStorage.removeItem('scai_auth_demo');
    setToken(null);
    setUser(null);
    setIsDemoSession(false);
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: Boolean(token),
        isDemoSession,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
