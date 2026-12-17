import { CheckCircle2, Globe, RefreshCw, Save, WifiOff } from 'lucide-react';
import { useState } from 'react';
import Header from '../components/Header';
import {
  DEFAULT_API_BASE_URL,
  getApiBaseUrl,
  isForceDemoMode,
  setApiBaseUrl,
  setForceDemoMode,
  testBackendConnection,
} from '../services/api';

export default function Settings() {
  const [apiUrl, setApiUrl] = useState(getApiBaseUrl());
  const [demoMode, setDemoMode] = useState(isForceDemoMode());
  const [testing, setTesting] = useState(false);
  const [connResult, setConnResult] = useState(null);
  const [savedMsg, setSavedMsg] = useState('');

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
    </div>
  );
}
