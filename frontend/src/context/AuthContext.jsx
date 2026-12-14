import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { authService } from '../services/authService.js';
import { setAccessToken } from '../services/apiClient.js';

const AuthContext = createContext(null);
const TOKEN_KEY = 'predictmed.access_token';

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [sessionEnded, setSessionEnded] = useState(false);

  const clearSession = useCallback(() => {
    sessionStorage.removeItem(TOKEN_KEY);
    setAccessToken(null);
    setUser(null);
  }, []);

  const expireSession = useCallback(() => {
    clearSession();
    setSessionEnded(true);
  }, [clearSession]);

  useEffect(() => {
    const token = sessionStorage.getItem(TOKEN_KEY);
    setAccessToken(token);
    if (!token) { setLoading(false); return; }
    authService.me().then(setUser).catch(() => { clearSession(); setSessionEnded(true); }).finally(() => setLoading(false));
  }, [clearSession]);

  const login = useCallback(async (credentials) => {
    const result = await authService.login(credentials);
    sessionStorage.setItem(TOKEN_KEY, result.access_token);
    setAccessToken(result.access_token);
    try {
      const profile = await authService.me();
      setUser(profile);
      setSessionEnded(false);
      return profile;
    } catch (error) { clearSession(); throw error; }
  }, [clearSession]);

  const logout = useCallback(async () => {
    try { if (sessionStorage.getItem(TOKEN_KEY)) await authService.logout(); }
    catch { /* Local sign-out still succeeds if the server session is already unavailable. */ }
    finally { clearSession(); }
  }, [clearSession]);

  const value = useMemo(() => ({ user, loading, sessionEnded, login, logout, expireSession, setUser }), [user, loading, sessionEnded, login, logout, expireSession]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() { const value = useContext(AuthContext); if (!value) throw new Error('useAuth must be used inside AuthProvider'); return value; }
