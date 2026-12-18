import { AlertTriangle, Check, Eye, History, Sparkles, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import Header from '../components/Header';
import Loading from '../components/Loading';
import Modal from '../components/Modal';
import StatusBadge from '../components/StatusBadge';
import {
  decideRecommendation,
  getRecommendations,
} from '../services/recommendationService';
import { subscribeRealtimeEvents } from '../services/websocketService';

export default function Recommendations() {
  const [items, setItems] = useState([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('All');
  const [selected, setSelected] = useState(null);
  const [note, setNote] = useState('');

  const loadRecommendations = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await getRecommendations();
      setItems(res.data);
      setIsMock(res.isMock);
    } catch (err) {
      setError(err?.message || 'Failed to load AI recommendations from backend.');
      setItems([]);
      setIsMock(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRecommendations();
    return subscribeRealtimeEvents((evt) => {
      if (
        evt.event === 'recommendation:created' ||
        evt.event === 'recommendation:decided' ||
        evt.event === 'workflow:updated'
      ) {
        loadRecommendations();
      }
    });
  }, [loadRecommendations]);

  async function handleDecision(id, decision) {
    setError('');
    try {
      const res = await decideRecommendation(id, decision, note);
      setItems((prev) =>
        prev.map((rec) => (rec.id === id ? { ...rec, ...res.data } : rec))
      );
      if (selected?.id === id) {
        setSelected((prev) => ({ ...prev, ...res.data }));
      }
      setNote('');
    } catch (err) {
      setError(err?.message || 'Failed to submit recommendation decision.');
    }
  }

  const filtered = useMemo(
    () => items.filter((r) => filter === 'All' || r.status === filter),
    [items, filter]
  );

  const historyItems = useMemo(
    () => items.filter((r) => r.status !== 'Pending'),
    [items]
  );

  return (
    <div className="space-y-6">
      <Header
        title="AI Recommendations & Approvals"
        subtitle="Human-in-the-loop governance for AI-proposed supply chain interventions."
        isMock={isMock}
      />

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {isMock && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <span className="font-semibold">Demo Simulation Notice:</span>{' '}
          Recommendations shown below are clearly marked demo scenarios because no
          live backend AI decision engine is currently connected.
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {['All', 'Pending', 'Approved', 'Rejected'].map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setFilter(tab)}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-medium transition-colors ${
              filter === tab
                ? 'bg-blue-600 text-white'
                : 'bg-[#0c162b] text-slate-400 border border-slate-800 hover:text-slate-200'
            }`}
          >
            {tab}
          </button>
        ))}
      </div>

      {loading ? (
        <Loading message="Loading AI recommendations..." />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {filtered.map((rec) => (
            <div key={rec.id} className="scai-card p-5 flex flex-col justify-between">
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs text-blue-300">{rec.id}</span>
                      <span className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                        <Sparkles className="h-3 w-3 text-blue-400" />
                        {isMock ? 'Demo Recommendation' : rec.sourceType || 'Live AI'}
                      </span>
                    </div>
                    <h3 className="mt-1.5 text-base font-semibold text-white">
                      {rec.title}
                    </h3>
                  </div>
                  <StatusBadge status={rec.status} />
                </div>

                <div className="mt-4 space-y-2.5 text-xs">
                  <div className="rounded-lg bg-[#081020] p-3 border border-slate-800">
                    <p className="font-semibold text-slate-400 uppercase tracking-wider text-[10px]">
                      Problem Description
                    </p>
                    <p className="mt-1 text-slate-200 leading-relaxed">
                      {rec.problemDescription}
                    </p>
                  </div>
                  <div className="rounded-lg bg-[#081020] p-3 border border-slate-800">
                    <p className="font-semibold text-blue-400 uppercase tracking-wider text-[10px]">
                      Suggested Action
                    </p>
                    <p className="mt-1 text-slate-200 leading-relaxed">
                      {rec.suggestedAction}
                    </p>
                  </div>
                  <div className="rounded-lg bg-emerald-950/20 p-3 border border-emerald-500/20">
                    <p className="font-semibold text-emerald-400 uppercase tracking-wider text-[10px]">
                      Expected Benefit
                    </p>
                    <p className="mt-1 text-emerald-100">{rec.expectedBenefit}</p>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-4 text-xs">
                  <div className="flex items-center gap-1.5">
                    <span className="text-slate-400">Risk:</span>
                    <StatusBadge status={rec.riskLevel} />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-slate-400">Priority:</span>
                    <StatusBadge status={rec.priority} />
                  </div>
                  <span className="text-slate-400">
                    Confidence: <strong className="text-white">{rec.confidence}%</strong>
                  </span>
                </div>
              </div>

              <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-4">
                <button
                  type="button"
                  onClick={() => setSelected(rec)}
                  className="scai-btn-secondary text-xs"
                >
                  <Eye className="h-3.5 w-3.5" />
                  View Details
                </button>

                {rec.status === 'Pending' && (
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleDecision(rec.id, 'reject')}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20 transition-colors"
                    >
                      <X className="h-3.5 w-3.5" />
                      Reject
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecision(rec.id, 'approve')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 text-xs font-medium text-white transition-colors"
                    >
                      <Check className="h-3.5 w-3.5" />
                      Approve
                    </button>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Recommendation History */}
      <div className="scai-card p-5">
        <div className="mb-3 flex items-center gap-2">
          <History className="h-4 w-4 text-blue-400" />
          <h2 className="text-sm font-semibold text-white">
            Recommendation Decision History
          </h2>
        </div>
        {historyItems.length === 0 ? (
          <p className="text-xs text-slate-400">No approved or rejected items yet.</p>
        ) : (
          <div className="space-y-2">
            {historyItems.map((h) => (
              <div
                key={h.id}
                className="flex flex-col gap-2 rounded-lg border border-slate-800 bg-[#081020] px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between"
              >
                <div>
                  <span className="font-mono text-blue-300 mr-2">{h.id}</span>
                  <span className="font-medium text-white">{h.title}</span>
                  {h.decisionNote && (
                    <p className="mt-1 text-slate-400">Note: {h.decisionNote}</p>
                  )}
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  <span className="text-slate-500">{h.decidedAt || h.createdAt}</span>
                  <StatusBadge status={h.status} />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <Modal
        isOpen={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={`Recommendation Details — ${selected?.id || ''}`}
      >
        {selected && (
          <div className="space-y-4 text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-white">{selected.title}</h3>
              <StatusBadge status={selected.status} />
            </div>
            <p className="text-slate-300 leading-relaxed">
              {selected.problemDescription}
            </p>
            <div className="rounded-lg bg-[#081020] p-3 border border-slate-800">
              <p className="font-semibold text-blue-300">Proposed Execution</p>
              <p className="mt-1 text-slate-200">{selected.suggestedAction}</p>
            </div>
            {selected.status === 'Pending' && (
              <>
                <div>
                  <label className="mb-1 block text-slate-300">
                    Operator Decision Note (Optional)
                  </label>
                  <input
                    type="text"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Reason for approval or rejection..."
                    className="scai-input"
                  />
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => handleDecision(selected.id, 'reject')}
                    className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 font-medium text-rose-300 hover:bg-rose-500/20"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDecision(selected.id, 'approve')}
                    className="rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 font-medium text-white"
                  >
                    Approve Action
                  </button>
                </div>
              </>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}
