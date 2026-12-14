import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext.jsx';
import { LoadingScreen } from './States.jsx';
import { setUnauthorizedHandler } from '../../services/apiClient.js';

export function ProtectedRoute({ roles, children }) {
  const { user, loading, expireSession } = useAuth();
  const location = useLocation();
  setUnauthorizedHandler(expireSession);
  if (loading) return <LoadingScreen label="Restoring secure session…" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/unauthorized" replace />;
  return children || <Outlet />;
}
