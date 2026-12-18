import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Cpu,
  History,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import {
  approveCandidate,
  getMLModelDetail,
  getSchedulerStatus,
  listMLModels,
  listPendingCandidates,
  listTrainingJobs,
  promoteCandidate,
  rejectCandidate,
  rollbackModel,
  startManualTraining,
  updateSchedulerConfig,
} from '../services/mlLifecycleService';

export default function MLLifecyclePanel() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';

  const [models, setModels] = useState([]);
  const [pending, setPending] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [scheduler, setScheduler] = useState(null);
  const [selectedModel, setSelectedModel] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [banner, setBanner] = useState('');

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [m, p, j, s] = await Promise.all([
        listMLModels(),
        listPendingCandidates(),
        listTrainingJobs({ limit: 20 }),
        getSchedulerStatus(),
      ]);
      setModels(m || []);
      setPending(p || []);
      setJobs(j || []);
      setScheduler(s);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load ML lifecycle data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const inspectModel = async (modelName) => {
    try {
      const detail = await getMLModelDetail(modelName);
      setSelectedModel(detail);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load model versions.');
    }
  };

  const handleStartTraining = async (modelName) => {
    setError('');
    setBanner('');
    try {
      const job = await startManualTraining(modelName);
      setBanner(`Training job ${job.job_code} for ${modelName}: ${job.status}.`);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to start training.');
    }
  };

  const handleCandidateAction = async (action, cand) => {
    const reason = window.prompt(`Enter ${action} reason for ${cand.model_name} (${cand.version}):`);
    if (!reason || reason.trim().length < 3) return;
    setError('');
    setBanner('');
    try {
      if (action === 'approve') {
        await approveCandidate(cand.model_name, cand.version, reason.trim());
        setBanner(`Candidate ${cand.version} approved.`);
      } else if (action === 'reject') {
        await rejectCandidate(cand.model_name, cand.version, reason.trim());
        setBanner(`Candidate ${cand.version} rejected.`);
      } else if (action === 'promote') {
        await promoteCandidate(cand.model_name, cand.version, reason.trim());
        setBanner(`Candidate ${cand.version} promoted to production.`);
      }
      await loadAll();
      if (selectedModel?.model_name === cand.model_name) {
        await inspectModel(cand.model_name);
      }
    } catch (err) {
      setError(err?.response?.data?.detail || `Failed to ${action} candidate.`);
    }
  };

  const handleRollback = async (modelName, targetVersion) => {
    const reason = window.prompt(`Enter rollback reason to restore ${modelName} v${targetVersion}:`);
    if (!reason || reason.trim().length < 3) return;
    setError('');
    setBanner('');
    try {
      await rollbackModel(modelName, targetVersion, reason.trim());
      setBanner(`Rolled back ${modelName} to ${targetVersion}.`);
      await loadAll();
      await inspectModel(modelName);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Rollback failed.');
    }
  };

  const handleSaveScheduler = async (e) => {
    e.preventDefault();
    if (!scheduler) return;
    setError('');
    setBanner('');
    try {
      const updated = await updateSchedulerConfig({
        training_enabled: scheduler.training_enabled,
        start_time: scheduler.start_time,
        end_time: scheduler.end_time,
        timezone: scheduler.timezone,
        cpu_threshold_pct: Number(scheduler.cpu_threshold_pct),
        ram_threshold_pct: Number(scheduler.ram_threshold_pct),
        min_idle_seconds: Number(scheduler.min_idle_seconds),
        check_interval_seconds: Number(scheduler.check_interval_seconds),
        max_concurrent_jobs: Number(scheduler.max_concurrent_jobs),
      });
      setScheduler(updated);
      setBanner('Idle training scheduler configuration saved.');
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to update scheduler config.');
    }
  };

  return (
    <div className="scai-card p-5 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Cpu className="h-5 w-5 text-blue-400" />
            ML Model Registry, Drift & Lifecycle Management
          </h2>
          <p className="text-xs text-slate-400">
            Admin-gated candidate training, PSI drift monitoring, human approval, atomic promotion, and rollback.
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh Registry
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}
      {banner && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
          {banner}
        </div>
      )}

      {/* 6 Capabilities Overview */}
      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {models.map((m) => (
          <div
            key={m.model_name}
            className="rounded-xl border border-slate-800 bg-[#081020] p-4 space-y-2 text-xs"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-white">{m.model_name}</span>
              <span
                className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                  m.is_retrainable
                    ? 'bg-blue-500/20 text-blue-300'
                    : 'bg-slate-700/60 text-slate-300'
                }`}
              >
                {m.capability_type}
              </span>
            </div>
            <p className="text-slate-400">
              Deployed: <strong className="text-slate-200">{m.deployed_version || 'N/A'}</strong> · Drift:{' '}
              <strong
                className={
                  m.drift_status === 'CRITICAL'
                    ? 'text-rose-400'
                    : m.drift_status === 'WARNING'
                    ? 'text-amber-300'
                    : 'text-emerald-400'
                }
              >
                {m.drift_status}
              </strong>
            </p>
            <p className="text-[11px] text-slate-500 line-clamp-2">{m.notes}</p>
            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                onClick={() => inspectModel(m.model_name)}
                className="rounded border border-slate-700 px-2.5 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
              >
                Versions & Audit
              </button>
              {isAdmin && m.is_retrainable && (
                <button
                  type="button"
                  onClick={() => handleStartTraining(m.model_name)}
                  className="inline-flex items-center gap-1 rounded bg-blue-600/25 px-2.5 py-1 text-[11px] text-blue-300 hover:bg-blue-600/40"
                >
                  <Play className="h-3 w-3" /> Train Candidate
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Pending Approval Candidates */}
      <div className="space-y-2">
        <h3 className="flex items-center gap-1.5 text-sm font-semibold text-white">
          <ShieldCheck className="h-4 w-4 text-amber-400" />
          Candidates Pending Approval / Promotion ({pending.length})
        </h3>
        {pending.length === 0 ? (
          <p className="text-xs text-slate-400">No candidate versions awaiting approval.</p>
        ) : (
          <div className="space-y-2">
            {pending.map((c) => (
              <div
                key={`${c.model_name}-${c.version}`}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-[#081020] p-3 text-xs"
              >
                <div>
                  <p className="font-semibold text-white">
                    {c.model_name} · {c.version}{' '}
                    <span className="ml-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                      {c.status}
                    </span>
                  </p>
                  <p className="text-slate-400">
                    Dataset: {c.dataset_version} · Metrics: {JSON.stringify(c.metrics)}
                  </p>
                </div>
                {isAdmin && (
                  <div className="flex gap-2">
                    {c.status === 'PENDING_APPROVAL' && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleCandidateAction('approve', c)}
                          className="inline-flex items-center gap-1 rounded bg-emerald-600/25 px-2.5 py-1 text-emerald-300 hover:bg-emerald-600/40"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => handleCandidateAction('reject', c)}
                          className="inline-flex items-center gap-1 rounded bg-rose-600/25 px-2.5 py-1 text-rose-300 hover:bg-rose-600/40"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </button>
                      </>
                    )}
                    {c.status === 'APPROVED' && (
                      <button
                        type="button"
                        onClick={() => handleCandidateAction('promote', c)}
                        className="rounded bg-blue-600 px-3 py-1 font-semibold text-white hover:bg-blue-500"
                      >
                        Promote to Production
                      </button>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Selected Model Version History & Rollback */}
      {selectedModel && (
        <div className="space-y-2 rounded-xl border border-slate-800 bg-[#081020] p-4">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-white">
              <History className="h-4 w-4 text-blue-400" />
              Version History: {selectedModel.model_name}
            </h3>
            <button
              type="button"
              onClick={() => setSelectedModel(null)}
              className="text-xs text-slate-400 hover:text-white"
            >
              Close
            </button>
          </div>
          <div className="space-y-2 text-xs">
            {(selectedModel.versions || []).map((v) => (
              <div
                key={v.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800/80 p-2.5"
              >
                <div>
                  <span className="font-semibold text-white">{v.version}</span>{' '}
                  <span className="text-slate-400">({v.status})</span>
                  <p className="text-[11px] text-slate-400">
                    Checksum: {v.artifact_checksum?.slice(0, 12)}… · Metrics: {JSON.stringify(v.metrics)}
                  </p>
                </div>
                {isAdmin &&
                  v.version !== selectedModel.deployed_version &&
                  ['ARCHIVED', 'ROLLED_BACK', 'APPROVED'].includes(v.status) && (
                    <button
                      type="button"
                      onClick={() => handleRollback(selectedModel.model_name, v.version)}
                      className="inline-flex items-center gap-1 rounded border border-amber-500/40 px-2.5 py-1 text-amber-300 hover:bg-amber-950/40"
                    >
                      <RotateCcw className="h-3 w-3" /> Rollback
                    </button>
                  )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Training Jobs & Scheduler Config */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-white">Recent Training Jobs</h3>
          <div className="space-y-2 text-xs">
            {jobs.length === 0 ? (
              <p className="text-slate-400">No training jobs recorded yet.</p>
            ) : (
              jobs.slice(0, 8).map((j) => (
                <div
                  key={j.id}
                  className="rounded-lg border border-slate-800 bg-[#081020] p-2.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">
                      {j.job_code} · {j.model_name}
                    </span>
                    <span className="text-[11px] text-blue-300">{j.status}</span>
                  </div>
                  <p className="text-[11px] text-slate-400">
                    Trigger: {j.trigger_type} · Duration: {j.duration_sec ?? 0}s
                    {j.postponement_reason ? ` · Note: ${j.postponement_reason}` : ''}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>

        {scheduler && (
          <form onSubmit={handleSaveScheduler} className="space-y-3 rounded-xl border border-slate-800 bg-[#081020] p-4 text-xs">
            <h3 className="text-sm font-semibold text-white">Idle-Time Training Scheduler</h3>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                disabled={!isAdmin}
                checked={scheduler.training_enabled}
                onChange={(e) =>
                  setScheduler({ ...scheduler, training_enabled: e.target.checked })
                }
              />
              Automatic Idle-Time Training Enabled
            </label>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                disabled={!isAdmin}
                value={scheduler.start_time}
                onChange={(e) => setScheduler({ ...scheduler, start_time: e.target.value })}
                placeholder="Start (HH:MM)"
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
              <input
                type="text"
                disabled={!isAdmin}
                value={scheduler.end_time}
                onChange={(e) => setScheduler({ ...scheduler, end_time: e.target.value })}
                placeholder="End (HH:MM)"
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
              <input
                type="number"
                disabled={!isAdmin}
                value={scheduler.cpu_threshold_pct}
                onChange={(e) =>
                  setScheduler({ ...scheduler, cpu_threshold_pct: e.target.value })
                }
                placeholder="CPU Threshold %"
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
              <input
                type="number"
                disabled={!isAdmin}
                value={scheduler.ram_threshold_pct}
                onChange={(e) =>
                  setScheduler({ ...scheduler, ram_threshold_pct: e.target.value })
                }
                placeholder="RAM Threshold %"
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
            </div>
            {scheduler.last_postponement_reason && (
              <p className="text-[11px] text-amber-300">
                Last postponement: {scheduler.last_postponement_reason}
              </p>
            )}
            {isAdmin && (
              <button
                type="submit"
                className="rounded-lg bg-blue-600 px-3 py-1.5 font-semibold text-white hover:bg-blue-500"
              >
                Save Scheduler Config
              </button>
            )}
          </form>
        )}
      </div>
    </div>
  );
}
