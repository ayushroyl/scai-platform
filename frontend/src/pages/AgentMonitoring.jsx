import { AlertCircle, Bot, Play, RefreshCw, Terminal } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import Header from '../components/Header';
import Loading from '../components/Loading';
import StatusBadge from '../components/StatusBadge';
import AgentDashboard from '../dashboards/AgentDashboard';
import { getAgents, triggerAgentSync } from '../services/agentService';
import { subscribeRealtimeEvents } from '../services/websocketService';

export default function AgentMonitoring() {
  const [agents, setAgents] = useState([]);
  const [logs, setLogs] = useState([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState('All');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  const loadAgents = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await getAgents();
      setAgents(res.data.agents || []);
      setLogs(res.data.logs || []);
      setIsMock(res.isMock);
    } catch (err) {
      setError(err?.message || 'Failed to load AI agents from backend.');
      setAgents([]);
      setLogs([]);
      setIsMock(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAgents();
    return subscribeRealtimeEvents((evt) => {
      if (evt.event === 'workflow:updated' || evt.event === 'recommendation:decided') {
        loadAgents();
      }
    });
  }, [loadAgents]);

  async function handleRunCheck(agent) {
    setNotice('');
    setError('');
    try {
      const res = await triggerAgentSync(agent.id);
      if (res.isMock || res.data?.simulated) {
        setNotice(
          `${agent.name}: Demo mode active — real backend agent execution was not performed.`
        );
      } else {
        setNotice(`${agent.name}: Execution request dispatched to backend.`);
        loadAgents();
      }
    } catch (err) {
      setError(`${agent.name}: ${err?.message || 'Agent execution failed.'}`);
    }
  }

  const filteredAgents = agents.filter(
    (a) => statusFilter === 'All' || a.status === statusFilter
  );

  return (
    <div className="space-y-6">
      <Header
        title="AI Agent Monitoring"
        subtitle="Real-time status, assigned tasks, accuracy scores, and execution telemetry for cognitive agents."
        isMock={isMock}
        actions={
          <button
            type="button"
            onClick={loadAgents}
            disabled={loading}
            className="scai-btn-secondary"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh Status
          </button>
        }
      />

      {error && (
        <div className="flex items-center gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="flex items-center gap-2.5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <AlertCircle className="h-4 w-4 shrink-0 text-amber-400" />
          <span>{notice}</span>
        </div>
      )}

      {loading ? (
        <Loading message="Loading cognitive agents..." />
      ) : (
        <>
          <AgentDashboard agents={agents} />

          {/* Status Filter */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-white">
              Agent Monitoring Cards
            </h2>
            <div className="flex flex-wrap gap-2">
              {['All', 'Active', 'Processing', 'Idle', 'Failed'].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                    statusFilter === st
                      ? 'bg-blue-600 text-white'
                      : 'bg-[#0c162b] text-slate-400 border border-slate-800 hover:text-slate-200'
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {filteredAgents.map((agent) => (
              <div
                key={agent.id}
                className="scai-card flex flex-col justify-between p-5"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-500/15 text-blue-400 border border-blue-500/20">
                        <Bot className="h-5 w-5" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold text-white">
                          {agent.name}
                        </h3>
                        <p className="text-xs text-slate-400">{agent.type}</p>
                      </div>
                    </div>
                    <StatusBadge status={agent.status} />
                  </div>

                  <div className="mt-4 rounded-lg bg-[#081020] p-3 border border-slate-800/80 text-xs">
                    <p className="text-slate-400">Assigned Task</p>
                    <p className="mt-1 text-slate-200 leading-relaxed">
                      {agent.taskAssigned}
                    </p>
                  </div>

                  <div className="mt-4 grid grid-cols-3 gap-2 text-xs">
                    <div>
                      <p className="text-slate-400">Accuracy</p>
                      <p className="font-semibold text-white">
                        {agent.performance}%
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-400">Last Result</p>
                      <StatusBadge status={agent.lastResult} className="mt-0.5" />
                    </div>
                    <div>
                      <p className="text-slate-400">Latency</p>
                      <p className="font-semibold text-slate-200">
                        {agent.latencyMs} ms
                      </p>
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-slate-800 pt-3 text-xs">
                  <span className="text-slate-500">
                    Last run: {agent.lastExecution}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleRunCheck(agent)}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-[#0d1930] px-2.5 py-1 font-medium text-blue-300 hover:bg-slate-800"
                  >
                    <Play className="h-3 w-3" />
                    {isMock ? 'Check Runtime' : 'Execute'}
                  </button>
                </div>
              </div>
            ))}
          </div>

          {/* Agent Activity Logs */}
          <div className="scai-card p-5">
            <div className="mb-3 flex items-center gap-2">
              <Terminal className="h-4 w-4 text-blue-400" />
              <h2 className="text-sm font-semibold text-white">
                Agent Activity Logs {isMock ? '(Demo Telemetry)' : ''}
              </h2>
            </div>
            <div className="space-y-2 font-mono text-xs">
              {logs.map((log) => (
                <div
                  key={log.id}
                  className="flex flex-col gap-1 rounded-lg border border-slate-800/80 bg-[#081020] px-3.5 py-2.5 sm:flex-row sm:items-center sm:gap-3"
                >
                  <span className="text-slate-500 shrink-0">{log.timestamp}</span>
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold ${
                      log.level === 'ERROR'
                        ? 'bg-rose-500/20 text-rose-300'
                        : log.level === 'WARNING'
                        ? 'bg-amber-500/20 text-amber-300'
                        : log.level === 'SUCCESS'
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : 'bg-blue-500/20 text-blue-300'
                    }`}
                  >
                    {log.level}
                  </span>
                  <span className="font-semibold text-blue-300 shrink-0">
                    [{log.agent}]
                  </span>
                  <span className="text-slate-300">{log.message}</span>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
