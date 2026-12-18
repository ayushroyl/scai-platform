import { CheckCircle2, Globe, RefreshCw, Save, Shield, WifiOff } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import Header from '../components/Header';
import { useAuth } from '../context/AuthContext';
import api, {
  DEFAULT_API_BASE_URL,
  getApiBaseUrl,
  isForceDemoMode,
  setApiBaseUrl,
  setForceDemoMode,
  testBackendConnection,
} from '../services/api';

export default function Settings() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [apiUrl, setApiUrl] = useState(getApiBaseUrl());
  const [demoMode, setDemoMode] = useState(isForceDemoMode());
  const [testing, setTesting] = useState(false);
  const [connResult, setConnResult] = useState(null);
  const [savedMsg, setSavedMsg] = useState('');
  const [users, setUsers] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [userMsg, setUserMsg] = useState('');
  const [whForm, setWhForm] = useState({ code: '', name: '', location: '', latitude: '', longitude: '' });

  const loadAdminScopeData = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const [uRes, whRes] = await Promise.all([
        api.get('/auth/users'),
        api.get('/orders/warehouses').catch(() => ({ data: [] })),
      ]);
      setUsers(Array.isArray(uRes.data) ? uRes.data : []);
      setWarehouses(Array.isArray(whRes.data) ? whRes.data : []);
    } catch {
      // Ignore in offline/demo mode
    }
  }, [isAdmin]);

  useEffect(() => {
    loadAdminScopeData();
  }, [loadAdminScopeData]);

  async function handleWarehouseAssign(userId, warehouseIdStr) {
    setUserMsg('');
    const assigned_warehouse_id = warehouseIdStr ? Number(warehouseIdStr) : null;
    try {
      await api.patch(`/auth/users/${userId}/warehouse`, { assigned_warehouse_id });
      setUserMsg('Updated warehouse scope assignment.');
      await loadAdminScopeData();
    } catch (err) {
      setUserMsg(err?.response?.data?.detail || 'Failed to update warehouse scope.');
    }
  }

  async function handleCreateWarehouse(e) {
    e.preventDefault();
    setUserMsg('');
    try {
      await api.post('/orders/warehouses', {
        code: whForm.code.trim(),
        name: whForm.name.trim(),
        location: whForm.location.trim(),
        latitude: whForm.latitude !== '' ? Number(whForm.latitude) : null,
        longitude: whForm.longitude !== '' ? Number(whForm.longitude) : null,
      });
      setWhForm({ code: '', name: '', location: '', latitude: '', longitude: '' });
      setUserMsg('Warehouse created successfully.');
      await loadAdminScopeData();
    } catch (err) {
      setUserMsg(err?.response?.data?.detail || 'Failed to create warehouse.');
    }
  }

  function handleSave(e) {
    e.preventDefault();
    setApiBaseUrl(apiUrl);
    setForceDemoMode(demoMode);
    setSavedMsg('Configuration saved to browser storage.');
    setTimeout(() => setSavedMsg(''), 3000);
  }

  async function handleTestConnection() {
    setTesting(true);
    setApiBaseUrl(apiUrl);
    const res = await testBackendConnection();
    setConnResult(res);
    setTesting(false);
  }

  function handleResetDefault() {
    setApiUrl(DEFAULT_API_BASE_URL);
    setApiBaseUrl(DEFAULT_API_BASE_URL);
    setForceDemoMode(false);
    setDemoMode(false);
    setSavedMsg('Restored default environment endpoint.');
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <Header
        title="Platform Settings"
        subtitle="Configure backend API endpoints, demo fallback mode, and connectivity diagnostics."
      />

      <form onSubmit={handleSave} className="scai-card p-6 space-y-5">
        <div>
          <label
            htmlFor="apiBaseUrl"
            className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-300"
          >
            Backend API Base URL
          </label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <Globe className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                id="apiBaseUrl"
                type="url"
                value={apiUrl}
                onChange={(e) => setApiUrl(e.target.value)}
                className="scai-input pl-9"
                placeholder="http://localhost:8000/api"
              />
            </div>
            <button
              type="button"
              onClick={handleTestConnection}
              disabled={testing}
              className="scai-btn-secondary shrink-0"
            >
              <RefreshCw className={`h-4 w-4 ${testing ? 'animate-spin' : ''}`} />
              {testing ? 'Probing...' : 'Test /health'}
            </button>
          </div>
          <p className="mt-1.5 text-xs text-slate-400">
            Defaults to <code>VITE_API_BASE_URL</code> ({DEFAULT_API_BASE_URL}).
          </p>
        </div>

        <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#081020] p-4">
          <div>
            <p className="text-sm font-medium text-white">Force Demo Mode</p>
            <p className="text-xs text-slate-400">
              Skip live API requests and display clearly labeled mock datasets.
            </p>
          </div>
          <input
            type="checkbox"
            checked={demoMode}
            onChange={(e) => setDemoMode(e.target.checked)}
            className="h-4 w-4 accent-blue-600 cursor-pointer"
          />
        </div>

        {connResult && (
          <div
            className={`flex items-start gap-2.5 rounded-lg border p-3.5 text-xs ${
              connResult.connected
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
                : 'border-rose-500/30 bg-rose-500/10 text-rose-200'
            }`}
          >
            {connResult.connected ? (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400 mt-0.5" />
            ) : (
              <WifiOff className="h-4 w-4 shrink-0 text-rose-400 mt-0.5" />
            )}
            <div>
              <p className="font-semibold">
                {connResult.connected
                  ? `Connected to ${connResult.baseUrl} (HTTP ${connResult.status})`
                  : `Could not reach ${connResult.baseUrl}/health`}
              </p>
              <p className="mt-0.5 opacity-90">
                {typeof connResult.details === 'string'
                  ? connResult.details
                  : JSON.stringify(connResult.details)}
              </p>
            </div>
          </div>
        )}

        {savedMsg && (
          <p className="text-xs font-medium text-emerald-400">{savedMsg}</p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-4">
          <button
            type="button"
            onClick={handleResetDefault}
            className="scai-btn-secondary text-xs"
          >
            Reset Defaults
          </button>
          <button type="submit" className="scai-btn-primary">
            <Save className="h-4 w-4" />
            Save Settings
          </button>
        </div>
      </form>

      {isAdmin && (
        <div className="scai-card p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Shield className="h-4 w-4 text-blue-400" />
                User Warehouse Scope Management (Admin Only)
              </h2>
              <p className="text-xs text-slate-400">
                Operators and viewers without an assigned warehouse are fail-closed and have zero shipment access.
              </p>
            </div>
          </div>
          {userMsg && <p className="text-xs font-medium text-blue-300">{userMsg}</p>}
          <form onSubmit={handleCreateWarehouse} className="grid grid-cols-1 gap-2 rounded-lg border border-slate-800 bg-[#081020] p-3 sm:grid-cols-6">
            <input
              type="text"
              required
              placeholder="Code (e.g. WH-BLR-01)"
              value={whForm.code}
              onChange={(e) => setWhForm({ ...whForm, code: e.target.value })}
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            />
            <input
              type="text"
              required
              placeholder="Warehouse Name"
              value={whForm.name}
              onChange={(e) => setWhForm({ ...whForm, name: e.target.value })}
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            />
            <input
              type="text"
              required
              placeholder="Location (City, State)"
              value={whForm.location}
              onChange={(e) => setWhForm({ ...whForm, location: e.target.value })}
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            />
            <input
              type="number"
              step="any"
              placeholder="Lat (optional)"
              value={whForm.latitude}
              onChange={(e) => setWhForm({ ...whForm, latitude: e.target.value })}
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            />
            <input
              type="number"
              step="any"
              placeholder="Lng (optional)"
              value={whForm.longitude}
              onChange={(e) => setWhForm({ ...whForm, longitude: e.target.value })}
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            />
            <button type="submit" className="rounded bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-500">
              Add Warehouse
            </button>
          </form>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Username</th>
                  <th className="py-2 pr-3">Role</th>
                  <th className="py-2">Assigned Warehouse Scope</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2 pr-3 font-medium text-white">{u.username}</td>
                    <td className="py-2 pr-3 uppercase text-slate-300">{u.role}</td>
                    <td className="py-2">
                      {u.role === 'operator' || u.role === 'viewer' ? (
                        <select
                          value={u.assigned_warehouse_id || ''}
                          onChange={(e) => handleWarehouseAssign(u.id, e.target.value)}
                          className="rounded border border-slate-700 bg-[#081020] px-2 py-1 text-xs text-slate-200"
                        >
                          <option value="">Unassigned (No Access)</option>
                          {warehouses.map((w) => (
                            <option key={w.id} value={w.id}>
                              {w.code} — {w.name}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="text-slate-500">N/A ({u.role})</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
