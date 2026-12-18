import { Activity, AlertTriangle, Play, Route, ShieldAlert, Sparkles, TrendingUp } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import Header from '../components/Header';
import MLLifecyclePanel from '../components/MLLifecyclePanel';
import StatusBadge from '../components/StatusBadge';
import {
  getWorkflows,
  runDemandForecast,
  runRouteOptimisation,
  runShipmentDelayCheck,
  submitDisruptionEvent,
} from '../services/analyticsService';
import { getRiskOverview } from '../services/simulationService';
import { subscribeRealtimeEvents } from '../services/websocketService';

export default function PredictiveAnalytics() {
  const [riskOverview, setRiskOverview] = useState(null);
  const [demandResult, setDemandResult] = useState(null);
  const [delayResult, setDelayResult] = useState(null);
  const [routeResult, setRouteResult] = useState(null);
  const [workflowResult, setWorkflowResult] = useState(null);
  const [workflows, setWorkflows] = useState([]);
  const [isMock, setIsMock] = useState(false);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  const [productId, setProductId] = useState('FOODS_1_001');
  const [storeId, setStoreId] = useState('CA_1');
  const [horizonDays, setHorizonDays] = useState(7);

  const loadWorkflows = useCallback(async () => {
    try {
      const [res, risk] = await Promise.all([
        getWorkflows(),
        getRiskOverview().catch(() => null),
      ]);
      setWorkflows(Array.isArray(res.data) ? res.data : []);
      setIsMock(res.isMock);
      if (risk) setRiskOverview(risk);
    } catch (err) {
      setError(err?.message || 'Failed to load workflows from backend.');
    }
  }, []);

  useEffect(() => {
    loadWorkflows();
    return subscribeRealtimeEvents((evt) => {
      if (evt.event === 'workflow:updated' || evt.event === 'recommendation:decided') {
        loadWorkflows();
      }
    });
  }, [loadWorkflows]);

  async function handleDemandForecast(e) {
    e.preventDefault();
    setError('');
    setBusy('demand');
    try {
      const res = await runDemandForecast({
        product_id: productId.trim(),
        store_id: storeId.trim(),
        horizon_days: Number(horizonDays),
      });
      if (res.isMock || !res.data) {
        setError('Demand forecasting requires live backend mode (disable Force Demo Mode).');
        setDemandResult(null);
      } else {
        setDemandResult(res.data);
      }
    } catch (err) {
      setError(err?.message || 'Demand forecast endpoint failed.');
      setDemandResult(null);
    } finally {
      setBusy('');
    }
  }

  async function handleDelayCheck() {
    setError('');
    setBusy('delay');
    try {
      const res = await runShipmentDelayCheck({
        shipment_id: 'SHIP-DEMO-001',
        scheduled_shipping_days: 2,
        shipping_mode: 'Second Class',
        order_item_quantity: 2,
        product_price: 99.99,
        sales: 199.98,
        latitude: 18.25,
        longitude: -66.03,
      });
      if (res.isMock || !res.data) {
        setError('Shipment delay prediction requires live backend mode.');
        setDelayResult(null);
      } else {
        setDelayResult(res.data);
      }
    } catch (err) {
      setError(err?.message || 'Shipment-delay endpoint failed.');
      setDelayResult(null);
    } finally {
      setBusy('');
    }
  }

  async function handleRouteOpt() {
    setError('');
    setBusy('route');
    try {
      const res = await runRouteOptimisation({ n_customers: 15, enforce_time_windows: true });
      if (res.isMock || !res.data) {
        setError('OR-Tools routing requires live backend mode.');
        setRouteResult(null);
      } else {
        setRouteResult(res.data);
      }
    } catch (err) {
      setError(err?.message || 'OR-Tools routing endpoint failed.');
      setRouteResult(null);
    } finally {
      setBusy('');
    }
  }

  async function handleTriggerWorkflow() {
    setError('');
    setBusy('workflow');
    try {
      const res = await submitDisruptionEvent({
        event_type: 'SHIPMENT_DELAYED',
        shipment_id: 'SHIP-DEMO-001',
        event_source: 'synthetic_demo',
        is_simulated: true,
        payload: {
          scheduled_shipping_days: 2,
          shipping_mode: 'Second Class',
          order_item_quantity: 2,
          product_price: 99.99,
          sales: 199.98,
          latitude: 18.25,
          longitude: -66.03,
          product_id: productId.trim(),
          store_id: storeId.trim(),
          supplier_id: '4342d4b2ba6b161468c63a7e7cfce593',
          dependent_order_ids: ['ORD-9001', 'ORD-9002'],
        },
      });
      if (res.isMock || !res.data) {
        setError('Event orchestrator requires live backend mode.');
        setWorkflowResult(null);
      } else {
        setWorkflowResult(res.data);
        loadWorkflows();
      }
    } catch (err) {
      setError(err?.message || 'Event orchestrator failed (operator/admin role required).');
      setWorkflowResult(null);
    } finally {
      setBusy('');
    }
  }

  return (
    <div className="space-y-6">
      <Header
        title="Predictive Analytics & Disruption Simulator"
        subtitle="Invoke live M5 XGBoost forecasts, DataCo shipment delay predictions, OR-Tools VRPTW routing, and 6-agent orchestration."
        isMock={isMock}
      />

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {riskOverview && (
        <div className="scai-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <ShieldAlert className="h-4 w-4 text-amber-400" />
              Predictive Risk Intelligence (Operational + ML)
            </h2>
            <span className="text-[11px] text-slate-400">
              Assessed: {new Date(riskOverview.assessment_timestamp).toLocaleString()}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
              <p className="text-slate-400">High-Risk Shipments</p>
              <p className="text-lg font-bold text-rose-300">{riskOverview.summary?.high_risk_shipments ?? 0}</p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
              <p className="text-slate-400">Stockout Warnings</p>
              <p className="text-lg font-bold text-amber-300">{riskOverview.summary?.stockout_warnings ?? 0}</p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
              <p className="text-slate-400">Orders at Risk</p>
              <p className="text-lg font-bold text-blue-300">{riskOverview.summary?.orders_at_risk ?? 0}</p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
              <p className="text-slate-400">Partners Low Data</p>
              <p className="text-lg font-bold text-slate-200">{riskOverview.summary?.distributors_low_data ?? 0}</p>
            </div>
          </div>
          {riskOverview.shipments?.length > 0 && (
            <div className="space-y-1.5 text-xs">
              <p className="font-semibold text-slate-300">Top Shipment Risk Assessments</p>
              {riskOverview.shipments.slice(0, 4).map((s) => (
                <div key={s.entity_id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-[#081020] px-3 py-2">
                  <div>
                    <span className="font-mono font-semibold text-white">{s.entity_id}</span>{' '}
                    <span className="text-slate-400">· Score {s.risk_score}/100 · Model {s.model_version}</span>
                    <p className="text-[11px] text-slate-400">{s.contributing_factors?.slice(0, 2).join(' · ')}</p>
                  </div>
                  <StatusBadge status={s.risk_category} />
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* M5 Demand Forecast */}
        <div className="scai-card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-blue-400" />
            <h2 className="text-sm font-semibold text-white">M5 Demand Forecasting (XGBoost)</h2>
          </div>
          <form onSubmit={handleDemandForecast} className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <input
              value={productId}
              onChange={(e) => setProductId(e.target.value)}
              placeholder="Product ID"
              className="scai-input text-xs"
            />
            <input
              value={storeId}
              onChange={(e) => setStoreId(e.target.value)}
              placeholder="Store ID"
              className="scai-input text-xs"
            />
            <select
              value={horizonDays}
              onChange={(e) => setHorizonDays(Number(e.target.value))}
              className="scai-input text-xs"
            >
              <option value={7}>7 Days</option>
              <option value={14}>14 Days</option>
              <option value={28}>28 Days</option>
            </select>
            <button type="submit" disabled={busy === 'demand'} className="scai-btn-primary sm:col-span-3 justify-center text-xs">
              <Play className="h-3.5 w-3.5" />
              {busy === 'demand' ? 'Forecasting...' : 'Run Demand Forecast'}
            </button>
          </form>
          {demandResult ? (
            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3 text-xs space-y-1">
              <p className="text-white font-semibold">
                Total Predicted Demand ({demandResult.forecast_horizon_days}d):{' '}
                <span className="text-blue-300">{demandResult.predicted_demand} units</span>
              </p>
              <p className="text-slate-400">
                80% Interval: [{demandResult.prediction_lower_total}, {demandResult.prediction_upper_total}] ({demandResult.model_name})
              </p>
            </div>
          ) : (
            <p className="text-xs text-slate-400">No forecast run yet.</p>
          )}
        </div>

        {/* Shipment Delay + OR-Tools Routing */}
        <div className="scai-card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Route className="h-4 w-4 text-emerald-400" />
            <h2 className="text-sm font-semibold text-white">Shipment Risk & Route Optimisation</h2>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={handleDelayCheck} disabled={busy === 'delay'} className="scai-btn-secondary text-xs">
              <Activity className="h-3.5 w-3.5" />
              {busy === 'delay' ? 'Scoring...' : 'Predict Sample Shipment Delay'}
            </button>
            <button type="button" onClick={handleRouteOpt} disabled={busy === 'route'} className="scai-btn-secondary text-xs">
              <Route className="h-3.5 w-3.5" />
              {busy === 'route' ? 'Solving VRP...' : 'Run OR-Tools VRPTW'}
            </button>
            <button type="button" onClick={handleTriggerWorkflow} disabled={busy === 'workflow'} className="scai-btn-primary text-xs">
              <Sparkles className="h-3.5 w-3.5" />
              {busy === 'workflow' ? 'Orchestrating...' : 'Trigger 6-Agent Delay Workflow'}
            </button>
          </div>
          {delayResult && (
            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3 text-xs">
              <p className="text-white font-semibold">
                {delayResult.shipment_id}: Delay Prob {(delayResult.delay_probability * 100).toFixed(1)}% • Est. {delayResult.predicted_delay_days} days
              </p>
              <p className="text-slate-400">Risk: {delayResult.risk_level?.toUpperCase()} ({delayResult.model_name})</p>
            </div>
          )}
          {routeResult && (
            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3 text-xs">
              <p className="text-white font-semibold">
                OR-Tools VRPTW: {routeResult.baseline?.total_distance_km} km → {routeResult.optimised?.total_distance_km} km ({routeResult.savings?.distance_reduction_pct}% saved)
              </p>
              <p className="text-amber-300">Note: Synthetic routing matrix (not live GPS).</p>
            </div>
          )}
          {workflowResult && (
            <div className="rounded-lg border border-blue-500/30 bg-blue-500/10 p-3 text-xs space-y-1">
              <p className="text-blue-200 font-semibold">
                Workflow {workflowResult.workflow_id} → {workflowResult.status}
              </p>
              <p className="text-slate-300">
                Recommended: {workflowResult.approval_request?.title} (Approval ID: {workflowResult.approval_request?.id})
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Persisted Workflow History */}
      <div className="scai-card p-5 space-y-3">
        <h2 className="text-sm font-semibold text-white">Persisted Multi-Agent Workflows</h2>
        {workflows.length === 0 ? (
          <p className="text-xs text-slate-400">No persisted workflows recorded yet.</p>
        ) : (
          <div className="space-y-2">
            {workflows.slice(0, 10).map((wf) => (
              <div
                key={wf.workflow_id}
                className="flex flex-col gap-2 rounded-lg border border-slate-800 bg-[#081020] px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between"
              >
                <div>
                  <p className="font-semibold text-white">
                    {wf.workflow_id} • {wf.event_type}{' '}
                    {wf.is_simulated_event && <span className="text-amber-300">(Simulated)</span>}
                  </p>
                  <p className="text-slate-400">
                    Agents: {(wf.dispatched_agents || []).join(', ')}
                  </p>
                </div>
                <StatusBadge status={wf.status} />
              </div>
            ))}
          </div>
        )}
      </div>

      <MLLifecyclePanel />
    </div>
  );
}
