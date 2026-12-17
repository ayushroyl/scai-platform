import { Activity, AlertOctagon, Bot, Cpu } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import StatCard from '../components/StatCard';

export default function AgentDashboard({ agents = [] }) {
  const activeCount = agents.filter(
    (a) => a.status === 'Active' || a.status === 'Processing'
  ).length;
  const idleCount = agents.filter((a) => a.status === 'Idle').length;
  const failedCount = agents.filter((a) => a.status === 'Failed').length;
  const avgPerf = agents.length
    ? (
        agents.reduce((sum, a) => sum + a.performance, 0) / agents.length
      ).toFixed(1)
    : 0;

  const chartData = agents.map((a) => ({
    name: a.name.split(' ')[0],
    performance: a.performance,
    latency: a.latencyMs,
  }));

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Registered AI Agents"
          value={agents.length}
          subtitle="Cognitive orchestrators"
          icon={Bot}
          accent="blue"
        />
        <StatCard
          title="Active / Processing"
          value={activeCount}
          subtitle="Currently monitoring"
          icon={Activity}
          accent="emerald"
        />
        <StatCard
          title="Idle Agents"
          value={idleCount}
          subtitle="Awaiting trigger or approval"
          icon={Cpu}
          accent="amber"
        />
        <StatCard
          title="Failed / Degraded"
          value={failedCount}
          subtitle={`Avg accuracy ${avgPerf}%`}
          icon={AlertOctagon}
          accent={failedCount > 0 ? 'rose' : 'emerald'}
        />
      </div>

      <div className="scai-card p-5">
        <h2 className="mb-4 text-sm font-semibold text-white">
          Agent Accuracy Score (%)
        </h2>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
              <YAxis stroke="#94a3b8" fontSize={11} domain={[0, 100]} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0b1426',
                  borderColor: '#1e293b',
                  borderRadius: '8px',
                  color: '#f8fafc',
                }}
              />
              <Bar dataKey="performance" name="Accuracy %" fill="#3b82f6" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
