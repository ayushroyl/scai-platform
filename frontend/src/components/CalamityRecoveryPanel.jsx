import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Compass,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import {
  analyzeDisruptionImpact,
  approveRecoveryPlan,
  executeRecoveryPlan,
  generateRecoveryPlans,
  getDisruptionIncidents,
  getIncidentsOverview,
  getRecoveryExecutions,
  getRecoveryPlans,
  rejectRecoveryPlan,
  reportDisruptionIncident,
  verifyDisruptionIncident,
} from '../services/disruptionService';
import StatusBadge from './StatusBadge';

const DISRUPTION_TYPES = [
  'Flood',
  'Landslide',
  'Road closure',
  'Accident',
  'Vehicle breakdown',
  'Fire',
  'Severe weather',
  'Transportation strike',
  'Port or warehouse closure',
  'Cargo damaged',
  'Goods missing',
  'Partial shipment loss',
  'Shipment delayed',
  'Shipment rejected',
  'Unexpected delivery failure',
  'Supplier unavailable',
  'Distributor unable to fulfil',
  'Warehouse unavailable',
  'Inventory shortage',
  'Sudden supplier lead-time increase',
];

export default function CalamityRecoveryPanel() {
  const [overview, setOverview] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [selected, setSelected] = useState(null);
  const [impact, setImpact] = useState(null);
  const [plans, setPlans] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');
  const [form, setForm] = useState({
    disruption_type: 'Flood',
    title: '',
    severity_level: 'HIGH',
    affected_location: '',
    reported_affected_qty: 100,
    evidence_reference: '',
    is_synthetic: true,
  });

  const loadAll = useCallback(async () => {
    setError('');
    try {
      const [ov, inc] = await Promise.all([
        getIncidentsOverview(),
        getDisruptionIncidents(),
      ]);
      setOverview(ov);
      setIncidents(Array.isArray(inc) ? inc : []);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load calamity incidents');
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSelectIncident = async (inc) => {
    setSelected(inc);
    setImpact(null);
    try {
      const [planRows, execRows] = await Promise.all([
        getRecoveryPlans(inc.id),
        getRecoveryExecutions(inc.id),
      ]);
      setPlans(Array.isArray(planRows) ? planRows : []);
      setExecutions(Array.isArray(execRows) ? execRows : []);
    } catch {
      setPlans([]);
      setExecutions([]);
    }
  };

  const handleReport = async (e) => {
    e.preventDefault();
    setError('');
    setSuccessMsg('');
    try {
      const created = await reportDisruptionIncident({
        ...form,
        reported_affected_qty: Number(form.reported_affected_qty),
        idempotency_key: `UI-${Date.now()}`,
      });
      setForm((f) => ({ ...f, title: '', affected_location: '', evidence_reference: '' }));
      setSuccessMsg(`Reported disruption ${created.disruption_code} (${created.lifecycle_status}).`);
      await loadAll();
      await handleSelectIncident(created);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to report disruption');
    }
  };

  const handleVerify = async (inc) => {
    setError('');
    setSuccessMsg('');
    try {
      const updated = await verifyDisruptionIncident(inc.id, {
        confirmed_damage_qty: 0,
        confirmed_missing_qty: 0,
        evidence_reference: inc.evidence_reference || 'VERIFIED-BY-OPERATOR',
      });
      setSuccessMsg(`Verified ${updated.disruption_code}.`);
      await loadAll();
      await handleSelectIncident(updated);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Verification failed');
    }
  };

  const handleAnalyzeImpact = async (inc) => {
    setError('');
    try {
      const imp = await analyzeDisruptionImpact(inc.id);
      setImpact(imp);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Impact analysis failed');
    }
  };

  const handleGeneratePlans = async (inc) => {
    setError('');
    setSuccessMsg('');
    try {
      const generated = await generateRecoveryPlans(inc.id);
      setPlans(Array.isArray(generated) ? generated : []);
      setSuccessMsg(`Generated ${generated.length} ranked recovery strategies.`);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Recovery plan generation failed');
    }
  };

  const handleApprovePlan = async (plan) => {
    if (!window.confirm(`Approve strategy ${plan.plan_code}: ${plan.title}?`)) return;
    setError('');
    setSuccessMsg('');
    try {
      await approveRecoveryPlan(plan.id);
      setSuccessMsg(`Approved ${plan.plan_code}.`);
      if (selected) await handleSelectIncident(selected);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Approval failed');
    }
  };

  const handleRejectPlan = async (plan) => {
    setError('');
    try {
      await rejectRecoveryPlan(plan.id);
      if (selected) await handleSelectIncident(selected);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Rejection failed');
    }
  };

  const handleExecutePlan = async (plan) => {
    setError('');
    setSuccessMsg('');
    try {
      const ex = await executeRecoveryPlan(plan.id, `EXEC-${plan.id}-${Date.now()}`);
      setSuccessMsg(
        `Execution ${ex.execution_code} (${ex.status}): recovered ${ex.recovered_qty}u, remaining shortage ${ex.remaining_shortage_qty}u.`
      );
      if (selected) await handleSelectIncident(selected);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Execution failed');
    }
  };

  return (
    <div className="space-y-6 rounded-xl border border-slate-800 bg-[#0b1324] p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-white">
            Calamity & Recovery Orchestration Tower
          </h2>
          <p className="text-xs text-slate-400">
            Verify disruptions, analyse downstream impact, compare recovery alternatives, and approve execution
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-200">
          <AlertTriangle className="h-4 w-4 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {successMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* Overview KPIs */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5 text-xs">
        <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3">
          <p className="text-slate-400">Active Calamities</p>
          <p className="mt-1 text-lg font-bold text-white">{overview?.total_active ?? 0}</p>
        </div>
        <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3">
          <p className="text-slate-400">Critical Severity</p>
          <p className="mt-1 text-lg font-bold text-rose-400">{overview?.critical_count ?? 0}</p>
        </div>
        <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3">
          <p className="text-slate-400">Pending Approvals</p>
          <p className="mt-1 text-lg font-bold text-amber-400">{overview?.pending_approvals ?? 0}</p>
        </div>
        <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3">
          <p className="text-slate-400">Recovery In Progress</p>
          <p className="mt-1 text-lg font-bold text-cyan-400">{overview?.recovery_in_progress ?? 0}</p>
        </div>
        <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3">
          <p className="text-slate-400">Resolved</p>
          <p className="mt-1 text-lg font-bold text-emerald-400">{overview?.resolved_count ?? 0}</p>
        </div>
      </div>

      {/* Report Form + Incidents List */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <form onSubmit={handleReport} className="space-y-3 rounded-lg border border-slate-800 bg-[#0f1a31] p-4 text-xs">
          <div className="flex items-center gap-2 font-semibold text-white">
            <Plus className="h-4 w-4 text-indigo-400" />
            Report Disruption / Calamity
          </div>
          <select
            value={form.disruption_type}
            onChange={(e) => setForm((f) => ({ ...f, disruption_type: e.target.value }))}
            className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-2 text-white"
          >
            {DISRUPTION_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
          <input
            required
            placeholder="Incident Title (e.g. NH-48 Flood Blockage)"
            value={form.title}
            onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
            className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-2 text-white"
          />
          <div className="grid grid-cols-2 gap-2">
            <select
              value={form.severity_level}
              onChange={(e) => setForm((f) => ({ ...f, severity_level: e.target.value }))}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-2 text-white"
            >
              <option value="LOW">LOW</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="HIGH">HIGH</option>
              <option value="CRITICAL">CRITICAL</option>
            </select>
            <input
              type="number"
              min={0}
              placeholder="Affected Qty"
              value={form.reported_affected_qty}
              onChange={(e) => setForm((f) => ({ ...f, reported_affected_qty: e.target.value }))}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-2 text-white"
            />
          </div>
          <input
            placeholder="Affected Location"
            value={form.affected_location}
            onChange={(e) => setForm((f) => ({ ...f, affected_location: e.target.value }))}
            className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-2 text-white"
          />
          <input
            placeholder="Evidence / Reference"
            value={form.evidence_reference}
            onChange={(e) => setForm((f) => ({ ...f, evidence_reference: e.target.value }))}
            className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-2 text-white"
          />
          <button
            type="submit"
            className="w-full rounded-lg bg-indigo-600 px-3 py-2 font-semibold text-white hover:bg-indigo-500"
          >
            Submit Report
          </button>
        </form>

        <div className="space-y-3 lg:col-span-2">
          {incidents.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-400">
              No operational calamity incidents reported yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-3">Code</th>
                    <th className="py-2 pr-3">Type / Title</th>
                    <th className="py-2 pr-3">Severity</th>
                    <th className="py-2 pr-3">Lifecycle</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {incidents.map((inc) => (
                    <tr
                      key={inc.id}
                      onClick={() => handleSelectIncident(inc)}
                      className={`cursor-pointer hover:bg-slate-800/40 ${
                        selected?.id === inc.id ? 'bg-blue-950/30' : ''
                      }`}
                    >
                      <td className="py-2 pr-3 font-mono text-blue-300">{inc.disruption_code}</td>
                      <td className="py-2 pr-3">
                        <p className="font-medium text-white">{inc.title}</p>
                        <p className="text-[11px] text-slate-400">
                          {inc.disruption_type} {inc.is_synthetic ? '· [Simulated]' : ''}
                        </p>
                      </td>
                      <td className="py-2 pr-3">
                        <StatusBadge status={inc.severity_level} />
                      </td>
                      <td className="py-2 pr-3">
                        <StatusBadge status={inc.lifecycle_status} />
                      </td>
                      <td className="py-2 text-right space-x-1" onClick={(e) => e.stopPropagation()}>
                        {inc.verification_status !== 'CONFIRMED' && (
                          <button
                            type="button"
                            onClick={() => handleVerify(inc)}
                            className="rounded bg-blue-600 px-2 py-1 text-[11px] text-white hover:bg-blue-500"
                          >
                            Verify
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleAnalyzeImpact(inc)}
                          className="rounded border border-slate-600 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                        >
                          Impact
                        </button>
                        <button
                          type="button"
                          onClick={() => handleGeneratePlans(inc)}
                          className="rounded bg-indigo-600 px-2 py-1 text-[11px] text-white hover:bg-indigo-500"
                        >
                          Plan
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Impact Analysis + Recovery Plans Comparison */}
      {impact && (
        <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-4 text-xs space-y-2">
          <div className="flex items-center gap-2 font-semibold text-white">
            <Activity className="h-4 w-4 text-cyan-400" />
            Impact Analysis: {impact.disruption_code} — {impact.impact_classification} (Score {impact.impact_score}/100)
          </div>
          <p className="text-slate-300">
            Affected Shipments: {impact.affected_shipments?.length ?? 0} · Affected Orders:{' '}
            {impact.affected_orders?.length ?? 0} · Total Affected Qty: {impact.total_affected_qty}
            {impact.recovery_urgency ? ` · Urgency: ${impact.recovery_urgency}` : ''}
            {impact.cargo_recovery_state ? ` · Cargo: ${impact.cargo_recovery_state}` : ''}
            {impact.estimated_financial_exposure != null
              ? ` · Est. Exposure: $${impact.estimated_financial_exposure}`
              : ''}
          </p>
          {impact.missing_information?.length > 0 && (
            <p className="text-amber-300">Uncertainty: {impact.missing_information.join(' ')}</p>
          )}
        </div>
      )}

      {plans.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-white">
            <Compass className="h-4 w-4 text-emerald-400" />
            Ranked Recovery Strategies
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {plans.map((p) => (
              <div key={p.id} className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3.5 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-white">{p.title}</span>
                  <StatusBadge status={p.approval_status} />
                </div>
                <p className="text-slate-300">
                  Score: <strong>{p.recovery_score}/100</strong> · Recovered: {p.replacement_qty}u · Remaining:{' '}
                  {p.remaining_shortage_qty}u · Cost: {p.estimated_cost ? `$${p.estimated_cost}` : 'N/A'}
                </p>
                <p className="text-[11px] text-slate-400">{p.rationale}</p>
                {Array.isArray(p.allocations) && p.allocations.length > 0 && (
                  <div className="rounded border border-slate-800 bg-slate-950/50 p-2 text-[11px] text-slate-300 space-y-0.5">
                    <p className="font-semibold text-blue-300">Partner Distributor Split:</p>
                    {p.allocations.map((al, i) => (
                      <p key={i}>
                        {al.distributor_name || `Distributor #${al.distributor_id}`}: {al.recommended_fulfill_qty ?? al.allocated_qty}u
                        {al.distance_km != null ? ` · ${al.distance_km} km` : ''}
                        {al.stock_verified === false ? ' · [Stale Stock - Confirm]' : ''}
                      </p>
                    ))}
                  </div>
                )}
                {p.explanation?.unverified_information?.length > 0 && (
                  <p className="text-[11px] text-amber-300">
                    Unverified: {p.explanation.unverified_information.join(' ')}
                  </p>
                )}
                {p.limitations?.length > 0 && (
                  <p className="text-[11px] text-amber-300">Limitations: {p.limitations.join(' ')}</p>
                )}
                <div className="flex gap-2 pt-1">
                  {p.approval_status === 'PENDING' && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleApprovePlan(p)}
                        className="rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-500"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRejectPlan(p)}
                        className="rounded border border-rose-500/40 px-2.5 py-1 text-[11px] text-rose-300 hover:bg-rose-950/60"
                      >
                        Reject
                      </button>
                    </>
                  )}
                  {p.approval_status === 'APPROVED' && (
                    <button
                      type="button"
                      onClick={() => handleExecutePlan(p)}
                      className="inline-flex items-center gap-1 rounded bg-cyan-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-cyan-500"
                    >
                      <Play className="h-3 w-3" />
                      Execute Approved Recovery
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {executions.length > 0 && (
        <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-4 text-xs space-y-2">
          <div className="flex items-center gap-2 font-semibold text-white">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            Recovery Execution History
          </div>
          {executions.map((ex) => (
            <div key={ex.id} className="flex items-center justify-between border-t border-slate-800 pt-2">
              <span className="font-mono text-blue-300">{ex.execution_code}</span>
              <span className="text-slate-300">{ex.notes}</span>
              <StatusBadge status={ex.status} />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
