import { Award, CheckSquare, ShieldAlert, Truck } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import StatCard from '../components/StatCard';

export default function SupplierDashboard({ suppliers = [] }) {
  const avgScore = suppliers.length
    ? (
        suppliers.reduce((sum, s) => sum + s.performanceScore, 0) /
        suppliers.length
      ).toFixed(1)
    : 0;
  const avgReliability = suppliers.length
    ? (
        suppliers.reduce((sum, s) => sum + s.deliveryReliability, 0) /
        suppliers.length
      ).toFixed(1)
    : 0;
  const avgFulfillment = suppliers.length
    ? (
        suppliers.reduce((sum, s) => sum + s.orderFulfillment, 0) /
        suppliers.length
      ).toFixed(1)
    : 0;
  const highRiskCount = suppliers.filter((s) => s.riskLevel === 'High').length;

  const chartData = suppliers.map((s) => ({
    name: s.name.split(' ')[0],
    performance: s.performanceScore,
    reliability: s.deliveryReliability,
    fulfillment: s.orderFulfillment,
  }));

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Avg Performance Score"
          value={`${avgScore}%`}
          subtitle={`${suppliers.length} active suppliers`}
          icon={Award}
          accent="blue"
        />
        <StatCard
          title="Delivery Reliability"
          value={`${avgReliability}%`}
          subtitle="On-time arrival rate"
          icon={Truck}
          accent="emerald"
        />
        <StatCard
          title="Order Fulfillment"
          value={`${avgFulfillment}%`}
          subtitle="Complete PO ratio"
          icon={CheckSquare}
          accent="cyan"
        />
        <StatCard
          title="High-Risk Suppliers"
          value={highRiskCount}
          subtitle="Requires diversification"
          icon={ShieldAlert}
          accent={highRiskCount > 0 ? 'rose' : 'emerald'}
        />
      </div>

      <div className="scai-card p-5">
        <h2 className="mb-4 text-sm font-semibold text-white">
          Supplier Benchmark Comparison (%)
        </h2>
        <div className="h-64">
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
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <Bar dataKey="performance" name="Performance" fill="#3b82f6" radius={[4, 4, 0, 0]} />
              <Bar dataKey="reliability" name="Reliability" fill="#10b981" radius={[4, 4, 0, 0]} />
              <Bar dataKey="fulfillment" name="Fulfillment" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
