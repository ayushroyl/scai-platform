import {
  Activity,
  AlertTriangle,
  Bell,
  Bot,
  Boxes,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  FlaskConical,
  LayoutDashboard,
  LineChart,
  Package,
  RefreshCw,
  Settings,
  ShoppingCart,
  Store,
  Truck,
  Users,
  X,
} from 'lucide-react';
import { NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const ALL_NAV_ITEMS = [
  { to: '/dashboard', label: 'Executive Overview', icon: LayoutDashboard, roles: ['admin', 'operator', 'viewer'] },
  { to: '/customer', label: 'Customer Portal', icon: Package, roles: ['customer'] },
  { to: '/distributor-portal', label: 'Distributor Portal', icon: Store, roles: ['distributor'] },
  { to: '/driver-portal', label: 'Driver Portal', icon: Truck, roles: ['driver'] },
  { to: '/shipments', label: 'Shipments', icon: Truck, roles: ['admin', 'operator', 'viewer'] },
  { to: '/reconciliation', label: 'Reconciliation', icon: ClipboardCheck, roles: ['admin', 'operator'] },
  { to: '/orders', label: 'Orders', icon: ShoppingCart, roles: ['admin', 'operator'] },
  { to: '/distributors', label: 'Distributors', icon: Building2, roles: ['admin', 'operator'] },
  { to: '/inventory', label: 'Inventory', icon: Boxes, roles: ['admin', 'operator', 'viewer'] },
  { to: '/replenishment', label: 'Replenishment', icon: RefreshCw, roles: ['admin', 'operator'] },
  { to: '/suppliers', label: 'Suppliers', icon: Users, roles: ['admin', 'operator', 'viewer'] },
  { to: '/agents', label: 'AI Agents', icon: Bot, roles: ['admin', 'operator', 'viewer'] },
  { to: '/disruptions', label: 'Disruptions', icon: AlertTriangle, roles: ['admin', 'operator'] },
  { to: '/notifications', label: 'Notifications', icon: Bell, roles: ['admin', 'operator', 'driver', 'distributor', 'customer', 'viewer'] },
  { to: '/recommendations', label: 'AI Approvals', icon: CheckCircle2, roles: ['admin', 'operator'] },
  { to: '/analytics', label: 'ML & Simulator', icon: LineChart, roles: ['admin', 'operator', 'viewer'] },
  { to: '/simulator', label: 'What-If Simulator', icon: FlaskConical, roles: ['admin', 'operator', 'viewer'] },
  { to: '/settings', label: 'Settings', icon: Settings, roles: ['admin', 'operator', 'driver', 'distributor', 'customer'] },
];

export default function Sidebar({ isOpen, onClose }) {
  const { user } = useAuth();
  const role = user?.role || 'viewer';
  const NAV_ITEMS = ALL_NAV_ITEMS.filter((item) => item.roles.includes(role));
  return (
    <>
      {isOpen && (
        <div
          onClick={onClose}
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-800/90 bg-[#070f20] transition-transform duration-200 lg:static lg:translate-x-0 ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-800/90 px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-indigo-600 shadow-md shadow-blue-950/60">
              <Activity className="h-5 w-5 text-white" />
            </div>
            <div>
              <span className="block text-base font-bold tracking-wide text-white">
                SCAI
              </span>
              <span className="block text-[10px] font-medium uppercase tracking-widest text-blue-400">
                Cognitive Supply Chain
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              onClick={onClose}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3.5 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-gradient-to-r from-blue-600/25 to-indigo-600/10 text-blue-300 border border-blue-500/30'
                    : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100 border border-transparent'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800/90 p-4">
          <div className="rounded-lg border border-slate-800 bg-[#0b162c] p-3 text-xs">
            <p className="font-semibold text-slate-200">SCAI Platform v1.0</p>
            <p className="mt-0.5 text-slate-400">
              Enterprise Control Tower
            </p>
          </div>
        </div>
      </aside>
    </>
  );
}
