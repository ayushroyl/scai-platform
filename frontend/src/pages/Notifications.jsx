import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  CheckCheck,
  ExternalLink,
  RefreshCw,
  RotateCcw,
  Settings2,
  ShieldAlert,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import StatusBadge from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import {
  getDeliveryStatusSummary,
  getNotificationPreferences,
  listNotifications,
  listOperationalNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  retryNotificationDelivery,
  updateNotificationPreferences,
} from '../services/notificationService';
import { subscribeRealtimeEvents } from '../services/websocketService';

const CATEGORIES = [
  'ALL',
  'ORDER',
  'INVENTORY',
  'SHIPMENT',
  'DISRUPTION',
  'RECONCILIATION',
  'RECOVERY',
  'REPLENISHMENT',
  'DISTRIBUTOR',
  'SYSTEM',
];

const PRIORITIES = ['ALL', 'CRITICAL', 'HIGH', 'NORMAL', 'LOW'];

function priorityVariant(priority) {
  if (priority === 'CRITICAL' || priority === 'HIGH') return 'danger';
  if (priority === 'NORMAL') return 'info';
  return 'neutral';
}

export default function Notifications() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const isOperator = user?.role === 'operator' || user?.role === 'admin';

  const [tab, setTab] = useState('inbox');
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [opsItems, setOpsItems] = useState([]);
  const [deliverySummary, setDeliverySummary] = useState(null);
  const [prefs, setPrefs] = useState(null);

  const [readFilter, setReadFilter] = useState('ALL');
  const [categoryFilter, setCategoryFilter] = useState('ALL');
  const [priorityFilter, setPriorityFilter] = useState('ALL');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const limit = 20;

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [banner, setBanner] = useState('');

  const loadInbox = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = { limit, offset: page * limit };
      if (readFilter === 'UNREAD') params.is_read = false;
      if (readFilter === 'READ') params.is_read = true;
      if (categoryFilter !== 'ALL') params.category = categoryFilter;
      if (priorityFilter !== 'ALL') params.priority = priorityFilter;
      if (search.trim()) params.search = search.trim();

      const res = await listNotifications(params);
      setItems(res.items || []);
      setTotal(res.total || 0);
      setUnreadCount(res.unread_count || 0);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load notifications.');
    } finally {
      setLoading(false);
    }
  }, [page, readFilter, categoryFilter, priorityFilter, search]);

  const loadOps = useCallback(async () => {
    if (!isOperator) return;
    try {
      const [ops, summary] = await Promise.all([
        listOperationalNotifications({ limit: 50 }),
        getDeliveryStatusSummary(),
      ]);
      setOpsItems(ops || []);
      setDeliverySummary(summary);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load operational alerts.');
    }
  }, [isOperator]);

  const loadPrefs = useCallback(async () => {
    try {
      const data = await getNotificationPreferences();
      setPrefs(data);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load preferences.');
    }
  }, []);

  useEffect(() => {
    loadInbox();
  }, [loadInbox]);

  useEffect(() => {
    if (tab === 'operations') loadOps();
    if (tab === 'preferences') loadPrefs();
  }, [tab, loadOps, loadPrefs]);

  useEffect(() => {
    const unsub = subscribeRealtimeEvents((ev) => {
      if (ev.event === 'notification' || ev.event === 'resync') {
        loadInbox();
        if (tab === 'operations') loadOps();
      }
    });
    return unsub;
  }, [loadInbox, loadOps, tab]);

  const handleMarkRead = async (n) => {
    setError('');
    try {
      if (!n.is_read) {
        await markNotificationRead(n.id);
        await loadInbox();
      }
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to mark notification as read.');
    }
  };

  const handleMarkAllRead = async () => {
    setError('');
    setBanner('');
    try {
      const res = await markAllNotificationsRead();
      setBanner(`Marked ${res.marked_read} notification(s) as read.`);
      await loadInbox();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to mark all notifications as read.');
    }
  };

  const handleRetry = async (id) => {
    setError('');
    setBanner('');
    try {
      const updated = await retryNotificationDelivery(id);
      setBanner(
        `Retried notification #${id}: status=${updated.delivery_status} (attempts=${updated.delivery_attempts}).`
      );
      await loadOps();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Retry failed.');
    }
  };

  const handleSavePrefs = async (e) => {
    e.preventDefault();
    if (!prefs) return;
    setError('');
    setBanner('');
    try {
      const updated = await updateNotificationPreferences({
        in_app_enabled: prefs.in_app_enabled,
        websocket_enabled: prefs.websocket_enabled,
        email_enabled: prefs.email_enabled,
        sms_enabled: prefs.sms_enabled,
        email_address: prefs.email_address || '',
        phone_number: prefs.phone_number || '',
        enabled_categories: prefs.enabled_categories,
        min_priority: prefs.min_priority,
      });
      setPrefs(updated);
      setBanner('Notification preferences saved.');
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to update preferences.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-white">
            <Bell className="h-6 w-6 text-blue-400" />
            Notification Centre
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Role-scoped event notifications, WebSocket delivery tracking, and channel preferences.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleMarkAllRead}
            disabled={unreadCount === 0}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/80 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
          >
            <CheckCheck className="h-4 w-4 text-emerald-400" />
            Mark all read ({unreadCount})
          </button>
          <button
            type="button"
            onClick={() => (tab === 'operations' ? loadOps() : loadInbox())}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/80 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        <button
          type="button"
          onClick={() => setTab('inbox')}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${
            tab === 'inbox'
              ? 'bg-blue-600 text-white'
              : 'bg-slate-900 text-slate-300 hover:bg-slate-800'
          }`}
        >
          My Notifications ({total})
        </button>
        {isOperator && (
          <button
            type="button"
            onClick={() => setTab('operations')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium ${
              tab === 'operations'
                ? 'bg-blue-600 text-white'
                : 'bg-slate-900 text-slate-300 hover:bg-slate-800'
            }`}
          >
            <ShieldAlert className="h-4 w-4" />
            Operations & Delivery
          </button>
        )}
        <button
          type="button"
          onClick={() => setTab('preferences')}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium ${
            tab === 'preferences'
              ? 'bg-blue-600 text-white'
              : 'bg-slate-900 text-slate-300 hover:bg-slate-800'
          }`}
        >
          <Settings2 className="h-4 w-4" />
          Preferences
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {banner && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {banner}
        </div>
      )}

      {tab === 'inbox' && (
        <div className="space-y-4">
          {/* Filters */}
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <select
              value={readFilter}
              onChange={(e) => {
                setPage(0);
                setReadFilter(e.target.value);
              }}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            >
              <option value="ALL">All Statuses</option>
              <option value="UNREAD">Unread Only</option>
              <option value="READ">Read Only</option>
            </select>
            <select
              value={categoryFilter}
              onChange={(e) => {
                setPage(0);
                setCategoryFilter(e.target.value);
              }}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  Category: {c}
                </option>
              ))}
            </select>
            <select
              value={priorityFilter}
              onChange={(e) => {
                setPage(0);
                setPriorityFilter(e.target.value);
              }}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            >
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  Priority: {p}
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Search title or message..."
              value={search}
              onChange={(e) => {
                setPage(0);
                setSearch(e.target.value);
              }}
              className="min-w-[200px] flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
          </div>

          {/* List */}
          <div className="space-y-2.5">
            {items.length === 0 ? (
              <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-8 text-center text-sm text-slate-400">
                No notifications match your current filters.
              </div>
            ) : (
              items.map((n) => (
                <div
                  key={n.id}
                  className={`flex flex-col justify-between gap-3 rounded-xl border p-4 sm:flex-row sm:items-center ${
                    n.is_read
                      ? 'border-slate-800/80 bg-[#0b1329]/70 opacity-80'
                      : 'border-blue-500/40 bg-[#0d1833]'
                  }`}
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge variant={priorityVariant(n.priority)}>
                        {n.priority}
                      </StatusBadge>
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-300">
                        {n.category}
                      </span>
                      <span className="text-[11px] text-slate-400">
                        {n.created_at ? new Date(n.created_at).toLocaleString() : ''}
                      </span>
                      {!n.is_read && (
                        <span className="h-2 w-2 rounded-full bg-blue-400" title="Unread" />
                      )}
                    </div>
                    <h3 className="text-sm font-semibold text-white">{n.title}</h3>
                    <p className="text-xs text-slate-300">{n.message}</p>
                    <p className="text-[11px] text-slate-500">
                      Delivery: {n.delivery_status} · External: {n.external_status}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {!n.is_read && (
                      <button
                        type="button"
                        onClick={() => handleMarkRead(n)}
                        className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                      >
                        Mark read
                      </button>
                    )}
                    {n.action_url && (
                      <button
                        type="button"
                        onClick={() => navigate(n.action_url)}
                        className="inline-flex items-center gap-1 rounded-lg bg-blue-600/20 px-3 py-1.5 text-xs font-medium text-blue-300 hover:bg-blue-600/30"
                      >
                        Open <ExternalLink className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          {total > limit && (
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>
                Showing {page * limit + 1}–{Math.min((page + 1) * limit, total)} of {total}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  className="rounded border border-slate-700 px-3 py-1 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={(page + 1) * limit >= total}
                  onClick={() => setPage((p) => p + 1)}
                  className="rounded border border-slate-700 px-3 py-1 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {tab === 'operations' && isOperator && (
        <div className="space-y-4">
          {deliverySummary && (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
                <span className="text-xs text-slate-400">Total Persisted</span>
                <p className="mt-1 text-2xl font-bold text-white">{deliverySummary.total}</p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
                <span className="text-xs text-slate-400">Delivered (WS)</span>
                <p className="mt-1 text-2xl font-bold text-emerald-400">
                  {deliverySummary.by_delivery_status?.DELIVERED || 0}
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
                <span className="text-xs text-slate-400">Pending / Offline</span>
                <p className="mt-1 text-2xl font-bold text-amber-400">
                  {deliverySummary.by_delivery_status?.PENDING || 0}
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
                <span className="text-xs text-slate-400">Failed Deliveries</span>
                <p className="mt-1 text-2xl font-bold text-rose-400">
                  {deliverySummary.by_delivery_status?.FAILED || 0}
                </p>
              </div>
            </div>
          )}

          <div className="space-y-2.5">
            {opsItems.map((n) => (
              <div
                key={n.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-[#0b1329] p-4"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <StatusBadge variant={priorityVariant(n.priority)}>{n.priority}</StatusBadge>
                    <span className="text-xs font-medium text-slate-300">{n.category}</span>
                    <span className="text-xs text-slate-500">
                      Status: {n.delivery_status} (attempts: {n.delivery_attempts})
                    </span>
                  </div>
                  <p className="text-sm font-semibold text-white">{n.title}</p>
                  <p className="text-xs text-slate-300">{n.message}</p>
                  {n.last_delivery_error && (
                    <p className="flex items-center gap-1 text-xs text-rose-400">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      {n.last_delivery_error}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {n.delivery_status === 'FAILED' && (
                    <button
                      type="button"
                      onClick={() => handleRetry(n.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-950/30 px-3 py-1.5 text-xs text-amber-200 hover:bg-amber-900/50"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Retry
                    </button>
                  )}
                  {n.action_url && (
                    <button
                      type="button"
                      onClick={() => navigate(n.action_url)}
                      className="rounded-lg bg-blue-600/20 px-3 py-1.5 text-xs text-blue-300 hover:bg-blue-600/30"
                    >
                      Open Workflow
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'preferences' && prefs && (
        <form
          onSubmit={handleSavePrefs}
          className="max-w-2xl space-y-4 rounded-xl border border-slate-800 bg-[#0b1329] p-6"
        >
          <h2 className="text-base font-semibold text-white">Channel & Category Preferences</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex items-center gap-2 text-sm text-slate-200">
              <input
                type="checkbox"
                checked={prefs.in_app_enabled}
                onChange={(e) => setPrefs({ ...prefs, in_app_enabled: e.target.checked })}
              />
              In-App Notifications
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-200">
              <input
                type="checkbox"
                checked={prefs.websocket_enabled}
                onChange={(e) => setPrefs({ ...prefs, websocket_enabled: e.target.checked })}
              />
              Real-Time WebSocket Delivery
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-200">
              <input
                type="checkbox"
                checked={prefs.email_enabled}
                onChange={(e) => setPrefs({ ...prefs, email_enabled: e.target.checked })}
              />
              Email ({prefs.email_provider_configured ? 'Configured' : 'NOT_CONFIGURED'})
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-200">
              <input
                type="checkbox"
                checked={prefs.sms_enabled}
                onChange={(e) => setPrefs({ ...prefs, sms_enabled: e.target.checked })}
              />
              SMS ({prefs.sms_provider_configured ? 'Configured' : 'NOT_CONFIGURED'})
            </label>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              type="email"
              placeholder="Notification Email Address"
              value={prefs.email_address || ''}
              onChange={(e) => setPrefs({ ...prefs, email_address: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="text"
              placeholder="SMS Phone Number (+15551234567)"
              value={prefs.phone_number || ''}
              onChange={(e) => setPrefs({ ...prefs, phone_number: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Minimum Priority</label>
            <select
              value={prefs.min_priority}
              onChange={(e) => setPrefs({ ...prefs, min_priority: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            >
              {PRIORITIES.filter((p) => p !== 'ALL').map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
          <button
            type="submit"
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500"
          >
            Save Preferences
          </button>
        </form>
      )}
    </div>
  );
}
