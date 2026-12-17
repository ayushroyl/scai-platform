import {
  Activity,
  AlertTriangle,
  Bot,
  Boxes,
  CheckCircle2,
  LayoutDashboard,
  LineChart,
  Settings,
  Truck,
  Users,
  X,
} from 'lucide-react';
import { NavLink } from 'react-router-dom';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Executive Overview', icon: LayoutDashboard },
  { to: '/shipments', label: 'Shipments', icon: Truck },
  { to: '/inventory', label: 'Inventory', icon: Boxes },
  { to: '/suppliers', label: 'Suppliers', icon: Users },
  { to: '/agents', label: 'AI Agents', icon: Bot },
  { to: '/disruptions', label: 'Disruptions', icon: AlertTriangle },
  { to: '/recommendations', label: 'AI Approvals', icon: CheckCircle2 },
  { to: '/analytics', label: 'ML & Simulator', icon: LineChart },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export default function Sidebar({ isOpen, onClose }) {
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
