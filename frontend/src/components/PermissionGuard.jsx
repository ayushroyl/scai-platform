import { ShieldAlert } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export function getHomePathForRole(role) {
  if (role === 'customer') return '/customer';
  if (role === 'distributor') return '/distributor-portal';
  if (role === 'driver') return '/driver-portal';
  return '/dashboard';
}

export default function PermissionGuard({ allowedRoles, children }) {
  const { user } = useAuth();
  const role = user?.role || 'viewer';

  if (!allowedRoles || allowedRoles.includes(role)) {
    return children;
  }

  return (
    <div className="mx-auto max-w-lg rounded-xl border border-rose-500/40 bg-rose-950/30 p-6 text-center space-y-3">
      <ShieldAlert className="mx-auto h-8 w-8 text-rose-400" />
      <h2 className="text-lg font-semibold text-white">Access Restricted</h2>
      <p className="text-sm text-slate-300">
        Your role (<strong>{role}</strong>) does not have permission to view this workspace.
      </p>
      <Link
        to={getHomePathForRole(role)}
        className="inline-block rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-500"
      >
        Return to Authorised Workspace
      </Link>
    </div>
  );
}
