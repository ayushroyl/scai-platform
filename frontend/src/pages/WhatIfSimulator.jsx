import {
  AlertTriangle,
  BarChart3,
  FlaskConical,
  GitCompare,
  Play,
  RefreshCw,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import Header from '../components/Header';
import Loading from '../components/Loading';
import StatusBadge from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import {
  compareSimulations,
  getSimulations,
  runWhatIfSimulation,
} from '../services/simulationService';

const SCENARIO_OPTIONS = [
  { value: 'TRANSPORTATION_CALAMITY', label: 'Scenario A — Transportation Calamity' },
  { value: 'DISTRIBUTOR_FAILURE', label: 'Scenario B — Distributor Failure' },
  { value: 'DEMAND_SPIKE', label: 'Scenario C — Demand Spike' },
  { value: 'WAREHOUSE_LOSS', label: 'Scenario D — Warehouse Inventory Loss' },
  { value: 'SUPPLIER_DELAY', label: 'Scenario E — Supplier Lead-Time Delay' },
  { value: 'COMBINED', label: 'Scenario F — Combined Multi-Factor Scenario' },
];

export default function WhatIfSimulator() {
  const { user } = useAuth();
  const canRun = user?.role === 'admin' || user?.role === 'operator';
  const [simulations, setSimulations] = useState([]);
  const [selectedSim, setSelectedSim] = useState(null);
  const [compareIds, setCompareIds] = useState([]);
  const [comparison, setComparison] = useState([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');

  const [scenarioType, setScenarioType] = useState('TRANSPORTATION_CALAMITY');
  const [title, setTitle] = useState('');
  const [params, setParams] = useState({
    incident_type: 'Flood',
    delay_hours: 48,
    affected_pct: 100,
    affected_qty: 100,
    product_id: '',
    shipment_id: '',
    distributor_id: '',
    required_qty: 50,
    demand_increase_pct: 30,
    horizon_days: 14,
    baseline_daily_demand: 10,
    lost_qty: 40,
    additional_lead_time_days: 4,
  });

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const rows = await getSimulations();
      setSimulations(rows);
      if (rows.length > 0 && !selectedSim) {
        setSelectedSim(rows[0]);
      }
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load simulation history.');
    } finally {
      setLoading(false);
    }
  }, [selectedSim]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const handleRun = async (e) => {
    e.preventDefault();
    setRunning(true);
    setError('');
    try {
      let payloadParams = {};
      if (scenarioType === 'TRANSPORTATION_CALAMITY') {
        payloadParams = {
          incident_type: params.incident_type,
          delay_hours: Number(params.delay_hours),
          affected_pct: Number(params.affected_pct),
          affected_qty: Number(params.affected_qty),
          ...(params.product_id ? { product_id: Number(params.product_id) } : {}),
          ...(params.shipment_id ? { shipment_id: Number(params.shipment_id) } : {}),
        };
      } else if (scenarioType === 'DISTRIBUTOR_FAILURE') {
        payloadParams = {
          required_qty: Number(params.required_qty),
          ...(params.distributor_id ? { distributor_id: Number(params.distributor_id) } : {}),
          ...(params.product_id ? { product_id: Number(params.product_id) } : {}),
        };
      } else if (scenarioType === 'DEMAND_SPIKE') {
        payloadParams = {
          demand_increase_pct: Number(params.demand_increase_pct),
          horizon_days: Number(params.horizon_days),
          baseline_daily_demand: Number(params.baseline_daily_demand),
          ...(params.product_id ? { product_id: Number(params.product_id) } : {}),
        };
      } else if (scenarioType === 'WAREHOUSE_LOSS') {
        payloadParams = {
          lost_qty: Number(params.lost_qty),
          ...(params.product_id ? { product_id: Number(params.product_id) } : {}),
        };
      } else if (scenarioType === 'SUPPLIER_DELAY') {
        payloadParams = {
          additional_lead_time_days: Number(params.additional_lead_time_days),
        };
      } else if (scenarioType === 'COMBINED') {
        payloadParams = {
          scenarios: [
            {
              scenario_type: 'TRANSPORTATION_CALAMITY',
              params: {
                incident_type: params.incident_type,
                delay_hours: Number(params.delay_hours),
                affected_pct: Number(params.affected_pct),
                affected_qty: Number(params.affected_qty),
              },
            },
            {
              scenario_type: 'DEMAND_SPIKE',
              params: {
                demand_increase_pct: Number(params.demand_increase_pct),
                horizon_days: Number(params.horizon_days),
                baseline_daily_demand: Number(params.baseline_daily_demand),
              },
            },
          ],
        };
      }

      const sim = await runWhatIfSimulation({
        scenario_type: scenarioType,
        title: title.trim() || `${scenarioType} Simulation`,
        params: payloadParams,
      });
      setSelectedSim(sim);
      setTitle('');
      await loadHistory();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Simulation failed.');
    } finally {
      setRunning(false);
    }
  };

  const toggleCompare = (id) => {
    setCompareIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id].slice(-5)
    );
  };

  const handleCompare = async () => {
    if (compareIds.length < 2) return;
    setError('');
    try {
      const res = await compareSimulations(compareIds);
      setComparison(res.simulations || []);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Comparison failed.');
    }
  };

  const chartData = comparison.map((s) => ({
    name: s.simulation_code,
    shortage: s.results?.remaining_shortage ?? s.results?.estimated_shortage ?? 0,
    fulfilled: s.results?.quantity_fulfilled ?? 0,
    delayHours: s.results?.estimated_delay_hours ?? 0,
  }));

  if (loading && simulations.length === 0) {
    return <Loading message="Loading What-if Simulator..." />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Header
          title="What-If Disaster & Resilience Simulator"
          subtitle="Run isolated hypothetical scenarios on live snapshots without modifying operational inventory, orders, or shipments."
        />
        <button
          type="button"
          onClick={loadHistory}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh History
        </button>
      </div>

      <div className="rounded-xl border border-amber-500/40 bg-amber-950/30 px-4 py-3 text-xs text-amber-200 flex items-center gap-2">
        <FlaskConical className="h-4 w-4 text-amber-400 shrink-0" />
        <span>
          <strong>SIMULATED ENVIRONMENT:</strong> All runs below are marked <code>SIMULATED</code> and operate on read-only snapshots. Operational stock, reservations, and customer orders remain untouched.
        </span>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-xs text-rose-200 flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {canRun && (
          <form onSubmit={handleRun} className="scai-card p-5 space-y-3 text-xs">
            <h2 className="text-sm font-semibold text-white">Configure Simulation</h2>
            <div>
              <label className="block text-slate-400 mb-1">Scenario Type</label>
              <select
                value={scenarioType}
                onChange={(e) => setScenarioType(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-[#081020] px-2.5 py-2 text-white"
              >
                {SCENARIO_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Scenario Title</label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Monsoon Flood + 30% Demand Spike"
                className="w-full rounded-lg border border-slate-700 bg-[#081020] px-2.5 py-2 text-white"
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-slate-400 mb-1">Product ID (opt.)</label>
                <input
                  type="number"
                  value={params.product_id}
                  onChange={(e) => setParams((p) => ({ ...p, product_id: e.target.value }))}
                  className="w-full rounded border border-slate-700 bg-[#081020] px-2 py-1.5 text-white"
                />
              </div>
              {scenarioType === 'TRANSPORTATION_CALAMITY' && (
                <div>
                  <label className="block text-slate-400 mb-1">Delay (hours)</label>
                  <input
                    type="number"
                    min={0}
                    value={params.delay_hours}
                    onChange={(e) => setParams((p) => ({ ...p, delay_hours: e.target.value }))}
                    className="w-full rounded border border-slate-700 bg-[#081020] px-2 py-1.5 text-white"
                  />
                </div>
              )}
              {scenarioType === 'DEMAND_SPIKE' && (
                <div>
                  <label className="block text-slate-400 mb-1">Spike (%)</label>
                  <input
                    type="number"
                    min={0}
                    value={params.demand_increase_pct}
                    onChange={(e) => setParams((p) => ({ ...p, demand_increase_pct: e.target.value }))}
                    className="w-full rounded border border-slate-700 bg-[#081020] px-2 py-1.5 text-white"
                  />
                </div>
              )}
              {scenarioType === 'WAREHOUSE_LOSS' && (
                <div>
                  <label className="block text-slate-400 mb-1">Lost Qty</label>
                  <input
                    type="number"
                    min={0}
                    value={params.lost_qty}
                    onChange={(e) => setParams((p) => ({ ...p, lost_qty: e.target.value }))}
                    className="w-full rounded border border-slate-700 bg-[#081020] px-2 py-1.5 text-white"
                  />
                </div>
              )}
              {scenarioType === 'SUPPLIER_DELAY' && (
                <div>
                  <label className="block text-slate-400 mb-1">Extra Lead Days</label>
                  <input
                    type="number"
                    min={0}
                    value={params.additional_lead_time_days}
                    onChange={(e) => setParams((p) => ({ ...p, additional_lead_time_days: e.target.value }))}
                    className="w-full rounded border border-slate-700 bg-[#081020] px-2 py-1.5 text-white"
                  />
                </div>
              )}
              {scenarioType === 'DISTRIBUTOR_FAILURE' && (
                <div>
                  <label className="block text-slate-400 mb-1">Required Qty</label>
                  <input
                    type="number"
                    min={1}
                    value={params.required_qty}
                    onChange={(e) => setParams((p) => ({ ...p, required_qty: e.target.value }))}
                    className="w-full rounded border border-slate-700 bg-[#081020] px-2 py-1.5 text-white"
                  />
                </div>
              )}
            </div>

            <button
              type="submit"
              disabled={running}
              className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-3 py-2 font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? 'Running Simulation...' : 'Run Isolated Simulation'}
            </button>
          </form>
        )}

        <div className={`scai-card p-5 space-y-4 ${canRun ? 'lg:col-span-2' : 'lg:col-span-3'}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-white">
              Saved Simulations ({simulations.length})
            </h2>
            <button
              type="button"
              disabled={compareIds.length < 2}
              onClick={handleCompare}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-40"
            >
              <GitCompare className="h-3.5 w-3.5" />
              Compare Selected ({compareIds.length})
            </button>
          </div>

          {simulations.length === 0 ? (
            <p className="text-xs text-slate-400">No simulation runs recorded yet.</p>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {simulations.map((s) => (
                <div
                  key={s.id}
                  onClick={() => setSelectedSim(s)}
                  className={`cursor-pointer rounded-lg border p-3 text-xs flex items-center justify-between gap-2 ${
                    selectedSim?.id === s.id
                      ? 'border-blue-500 bg-blue-950/30'
                      : 'border-slate-800 bg-[#081020] hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    <input
                      type="checkbox"
                      checked={compareIds.includes(s.id)}
                      onChange={(e) => {
                        e.stopPropagation();
                        toggleCompare(s.id);
                      }}
                    />
                    <div>
                      <p className="font-semibold text-white">
                        {s.simulation_code} · {s.title}{' '}
                        <span className="ml-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                          SIMULATED
                        </span>
                      </p>
                      <p className="text-slate-400">
                        {s.scenario_type} · Snapshot {new Date(s.snapshot_timestamp).toLocaleString()}
                      </p>
                    </div>
                  </div>
                  <StatusBadge status={s.results?.risk_level || 'MEDIUM'} />
                </div>
              ))}
            </div>
          )}

          {selectedSim && (
            <div className="rounded-xl border border-slate-800 bg-[#081020] p-4 text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white">
                  Simulation Result — {selectedSim.simulation_code}
                </span>
                <span className="text-slate-400">Engine: {selectedSim.engine_version}</span>
              </div>
              <pre className="overflow-x-auto rounded bg-slate-950 p-3 text-[11px] text-emerald-300">
                {JSON.stringify(selectedSim.results, null, 2)}
              </pre>
              {selectedSim.assumptions?.length > 0 && (
                <p className="text-slate-400">
                  <strong>Assumptions:</strong> {selectedSim.assumptions.join(' ')}
                </p>
              )}
              {selectedSim.warnings?.length > 0 && (
                <p className="text-amber-300">
                  <strong>Warnings:</strong> {selectedSim.warnings.join(' ')}
                </p>
              )}
            </div>
          )}
        </div>
      </div>

      {comparison.length >= 2 && (
        <div className="scai-card p-5 space-y-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
            <BarChart3 className="h-4 w-4 text-cyan-400" />
            Side-by-Side Scenario Comparison (SIMULATED)
          </h2>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155' }} />
                <Bar dataKey="fulfilled" name="Fulfilled Qty" fill="#10b981" />
                <Bar dataKey="shortage" name="Remaining Shortage" fill="#f43f5e" />
                <Bar dataKey="delayHours" name="Est. Delay (h)" fill="#f59e0b" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}
