import { Bell, LogOut, Menu, ShieldAlert, User } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { isForceDemoMode } from '../services/api';
import {
  getUnreadCount,
  listNotifications,
  markNotificationRead,
} from '../services/notificationService';
import {
  subscribeConnectionState,
  subscribeRealtimeEvents,
} from '../services/websocketService';

export default function Navbar({ onMenuClick }) {
  const { user, logout, isDemoSession } = useAuth();
  const navigate = useNavigate();
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [recentAlerts, setRecentAlerts] = useState([]);
  const [wsState, setWsState] = useState('offline');

  const demoActive = isDemoSession || isForceDemoMode();

  const refreshBell = useCallback(async () => {
    if (demoActive) return;
    try {
      const [cnt, list] = await Promise.all([
        getUnreadCount(),
        listNotifications({ limit: 5 }),
      ]);
      setUnreadCount(cnt?.unread_count || 0);
      setRecentAlerts(list?.items || []);
    } catch {
      // Ignore transient network errors in header bell
    }
  }, [demoActive]);

  useEffect(() => {
    refreshBell();
    const unsubEvents = subscribeRealtimeEvents((ev) => {
      if (ev.event === 'notification' || ev.event === 'resync') {
        refreshBell();
      }
    });
    const unsubStatus = subscribeConnectionState(setWsState);
    return () => {
      unsubEvents();
      unsubStatus();
    };
  }, [refreshBell]);

  function handleLogout() {
    logout();
    navigate('/login');
  }

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-800/90 bg-[#070f20]/90 px-4 backdrop-blur-md sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onMenuClick}
          aria-label="Open navigation"
          className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>
        <div className="hidden sm:block">
          <p className="text-xs font-medium text-slate-400">
            Smart Cognitive AI Supply Chain Platform
          </p>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <span
          className={`hidden md:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${
            demoActive
              ? 'border-amber-500/30 bg-amber-500/10 text-amber-300'
              : wsState === 'connected'
              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
              : 'border-blue-500/30 bg-blue-500/10 text-blue-300'
          }`}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
          {demoActive
            ? 'Demo Mode Active'
            : wsState === 'connected'
            ? 'Live WS Connected'
            : wsState === 'reconnecting'
            ? 'WS Reconnecting'
            : 'API Ready'}
        </span>

        <div className="relative">
          <button
            type="button"
            onClick={() => setAlertsOpen((o) => !o)}
            aria-label="Notifications"
            className="relative rounded-lg border border-slate-800 bg-[#0d1930] p-2 text-slate-300 hover:bg-slate-800 hover:text-white transition-colors"
          >
            <Bell className="h-4 w-4" />
            {unreadCount > 0 && (
              <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white">
                {unreadCount > 99 ? '99+' : unreadCount}
              </span>
            )}
          </button>

          {alertsOpen && (
            <div className="scai-card absolute right-0 mt-2 w-80 p-3 shadow-2xl">
              <div className="mb-2 flex items-center justify-between border-b border-slate-800 pb-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  Notifications ({unreadCount} unread)
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setAlertsOpen(false);
                    navigate('/notifications');
                  }}
                  className="text-xs text-blue-400 hover:underline"
                >
                  View all
                </button>
              </div>
              <div className="space-y-2 text-xs">
                {recentAlerts.length === 0 ? (
                  <p className="py-3 text-center text-slate-400">No notifications yet.</p>
                ) : (
                  recentAlerts.map((n) => (
                    <button
                      key={n.id}
                      type="button"
                      onClick={async () => {
                        if (!n.is_read) {
                          try {
                            await markNotificationRead(n.id);
                            refreshBell();
                          } catch {
                            // Ignore
                          }
                        }
                        setAlertsOpen(false);
                        navigate(n.action_url || '/notifications');
                      }}
                      className={`flex w-full items-start gap-2 rounded-lg p-2.5 text-left transition-colors ${
                        n.is_read ? 'bg-[#081020]/60 opacity-75' : 'bg-[#0b1730] border border-blue-500/30'
                      }`}
                    >
                      <ShieldAlert
                        className={`mt-0.5 h-4 w-4 shrink-0 ${
                          n.priority === 'CRITICAL' || n.priority === 'HIGH'
                            ? 'text-rose-400'
                            : 'text-blue-400'
                        }`}
                      />
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium text-slate-200">{n.title}</p>
                        <p className="line-clamp-2 text-slate-400">{n.message}</p>
                      </div>
                    </button>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2.5 rounded-lg border border-slate-800 bg-[#0d1930] px-3 py-1.5">
          <User className="h-4 w-4 text-blue-400" />
          <div className="hidden sm:block text-left">
            <p className="text-xs font-semibold text-white leading-none">
              {user?.name || 'Operator'}
            </p>
            <p className="text-[11px] text-slate-400 mt-0.5">
              {user?.email || 'operator@scai.ai'}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleLogout}
          title="Sign out"
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-[#0d1930] px-3 py-2 text-xs font-medium text-slate-300 hover:border-rose-500/40 hover:bg-rose-500/10 hover:text-rose-300 transition-colors"
        >
          <LogOut className="h-4 w-4" />
          <span className="hidden sm:inline">Logout</span>
        </button>
      </div>
    </header>
  );
}
