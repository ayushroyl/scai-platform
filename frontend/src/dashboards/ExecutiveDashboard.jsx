import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  Clock,
  PackageCheck,
  ShieldAlert,
  Sparkles,
  TrendingUp,
  Truck,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Link } from 'react-router-dom';
import StatCard from '../components/StatCard';
import StatusBadge from '../components/StatusBadge';

const STATUS_COLORS = {
  'In Transit': '#3b82f6',
  Delivered: '#10b981',
  Delayed: '#f43f5e',
  Pending: '#f59e0b',
};

export default function ExecutiveDashboard({
  shipments = [],
  inventory = [],
  suppliers = [],
  disruptions = [],
  recommendations = [],
  isMock = true,
}) {
  const totalShipments = shipments.length;
  const activeShipments = shipments.filter(
    (s) => s.status === 'In Transit' || s.status === 'Pending'
  ).length;
  const deliveredShipments = shipments.filter(
    (s) => s.status === 'Delivered'
  ).length;
  const delayedShipments = shipments.filter(
    (s) => s.status === 'Delayed' || s.delayed
  ).length;

  const totalInventory = inventory.reduce((sum, item) => sum + (item.stock || 0), 0);
  const avgSupplierScore = suppliers.length
    ? Math.round(
        suppliers.reduce((sum, s) => sum + s.performanceScore, 0) /
          suppliers.length
      )
    : 0;

  const activeDisruptions = disruptions.filter((d) => d.status !== 'Resolved');
  const riskScore = Math.min(
    95,
    18 + delayedShipments * 11 + activeDisruptions.length * 9
  );
  const pendingRecommendations = recommendations.filter(
    (r) => r.status === 'Pending'
  ).length;

  const shipmentChartData = ['In Transit', 'Delivered', 'Delayed', 'Pending'].map(
    (status) => ({
      name: status,
      count: shipments.filter((s) => s.status === status).length,
      fill: STATUS_COLORS[status],
    })
  );

  const inventoryChartData = inventory.slice(0, 6).map((item) => ({
    sku: item.sku.split('-').slice(0, 2).join('-'),
    stock: item.stock,
    reorderPoint: item.reorderPoint,
  }));

  const supplierChartData = suppliers.map((s) => ({
    name: s.name.split(' ')[0],
    score: s.performanceScore,
    reliability: s.deliveryReliability,
  }));

  const criticalAlerts = [
    ...activeDisruptions.map((d) => ({
      id: d.id,
      title: `${d.type} — ${d.affectedShipment}`,
      detail: `${d.location} (${d.estimatedImpact})`,
      severity: d.severity,
      link: '/disruptions',
    })),
    ...inventory
      .filter((i) => i.status === 'Out of Stock')
      .map((i) => ({
        id: i.id,
        title: `Stockout: ${i.name}`,
        detail: `${i.warehouse} • 0 units remaining`,
        severity: 'Critical',
        link: '/inventory',
      })),
  ].slice(0, 5);

  const lowStockItems = inventory.filter((i) => i.status !== 'In Stock');
  const firstDelayed = shipments.find((s) => s.status === 'Delayed' || s.delayed);
  const aiInsights = [
    {
      id: 'INS-1',
      title: 'Corridor Risk Concentration',
      summary:
        delayedShipments > 0
          ? `${delayedShipments} shipment(s) flagged delayed${firstDelayed ? ` (e.g., ${firstDelayed.id})` : ''}. Review AI rerouting recommendations.`
          : 'All tracked freight lanes are operating within expected SLA thresholds.',
    },
    {
      id: 'INS-2',
      title: 'Inventory Replenishment Priority',
      summary:
        lowStockItems.length > 0
          ? `${lowStockItems.length} SKU(s) are below safety thresholds (starting with ${lowStockItems[0].sku}).`
          : 'All tracked warehouse SKUs are currently above safety stock.',
    },
    {
      id: 'INS-3',
      title: 'Supplier Tier Balancing',
      summary: suppliers.length
        ? `Average supplier composite score is ${avgSupplierScore}% across ${suppliers.length} monitored partner(s).`
        : 'No supplier score records loaded yet.',
    },
  ];

  return (
    <div className="space-y-6">
      {/* 8 Executive KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Shipments"
          value={totalShipments}
          subtitle="Tracked global freight"
          icon={Truck}
          accent="blue"
        />
        <StatCard
          title="Active Shipments"
          value={activeShipments}
          subtitle="In transit & pending dispatch"
          icon={Clock}
          accent="cyan"
        />
        <StatCard
          title="Delivered Shipments"
          value={deliveredShipments}
          subtitle="Completed within SLA"
          icon={PackageCheck}
          accent="emerald"
        />
        <StatCard
          title="Delayed Shipments"
          value={delayedShipments}
          subtitle="Requires route attention"
          icon={AlertTriangle}
          accent="rose"
        />
        <StatCard
          title="Total Inventory"
          value={totalInventory.toLocaleString()}
          subtitle={`${inventory.length} active SKUs`}
          icon={Boxes}
          accent="blue"
        />
        <StatCard
          title="Supplier Performance"
          value={`${avgSupplierScore}%`}
          subtitle={`${suppliers.length} monitored partners`}
          icon={TrendingUp}
          accent="emerald"
        />
        <StatCard
          title="Supply Chain Risk Score"
          value={`${riskScore}/100`}
          subtitle={riskScore > 50 ? 'Elevated disruption risk' : 'Moderate risk'}
          icon={ShieldAlert}
          accent={riskScore > 50 ? 'amber' : 'emerald'}
        />
        <StatCard
          title="AI Recommendations"
          value={recommendations.length}
          subtitle={`${pendingRecommendations} awaiting approval`}
          icon={CheckCircle2}
          accent="cyan"
        />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Shipment Status Chart */}
        <div className="scai-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Shipment Status Distribution
            </h2>
            <Link to="/shipments" className="text-xs text-blue-400 hover:underline">
              Details
            </Link>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={shipmentChartData}
                  dataKey="count"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={52}
                  outerRadius={82}
                  paddingAngle={4}
                >
                  {shipmentChartData.map((entry) => (
                    <Cell key={entry.name} fill={entry.fill} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0b1426',
                    borderColor: '#1e293b',
                    borderRadius: '8px',
                    color: '#f8fafc',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Inventory Overview Chart */}
        <div className="scai-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Inventory vs. Reorder Threshold
            </h2>
            <Link to="/inventory" className="text-xs text-blue-400 hover:underline">
              Details
            </Link>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={inventoryChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="sku" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0b1426',
                    borderColor: '#1e293b',
                    borderRadius: '8px',
                    color: '#f8fafc',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                <Bar dataKey="stock" name="Available" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                <Bar
                  dataKey="reorderPoint"
                  name="Reorder Point"
                  fill="#f59e0b"
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Supplier Performance Chart */}
        <div className="scai-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Supplier Performance & Reliability
            </h2>
            <Link to="/suppliers" className="text-xs text-blue-400 hover:underline">
              Details
            </Link>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={supplierChartData}>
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
                <Bar dataKey="score" name="Score %" fill="#10b981" radius={[4, 4, 0, 0]} />
                <Bar
                  dataKey="reliability"
                  name="Reliability %"
                  fill="#6366f1"
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Bottom Operational Panels */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Recent Shipment Activity */}
        <div className="scai-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Recent Shipment Activity
            </h2>
            <Link to="/shipments" className="text-xs text-blue-400 hover:underline">
              Manage
            </Link>
          </div>
          <div className="space-y-3">
            {shipments.slice(0, 5).map((shp) => (
              <div
                key={shp.id}
                className="flex items-center justify-between rounded-lg border border-slate-800/80 bg-[#081020] px-3.5 py-2.5"
              >
                <div className="min-w-0 pr-2">
                  <p className="text-xs font-semibold text-white">{shp.id}</p>
                  <p className="truncate text-xs text-slate-400">
                    {shp.origin} → {shp.destination}
                  </p>
                </div>
                <StatusBadge status={shp.status} />
              </div>
            ))}
          </div>
        </div>

        {/* Critical Alerts */}
        <div className="scai-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Critical Alerts</h2>
            <Link to="/disruptions" className="text-xs text-blue-400 hover:underline">
              Resolve
            </Link>
          </div>
          <div className="space-y-3">
            {criticalAlerts.length === 0 ? (
              <p className="text-sm text-slate-400">No active critical alerts.</p>
            ) : (
              criticalAlerts.map((alert) => (
                <Link
                  key={alert.id}
                  to={alert.link}
                  className="block rounded-lg border border-slate-800/80 bg-[#081020] p-3 hover:border-slate-700 transition-colors"
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-white truncate">
                      {alert.title}
                    </p>
                    <StatusBadge status={alert.severity} />
                  </div>
                  <p className="mt-1 text-xs text-slate-400">{alert.detail}</p>
                </Link>
              ))
            )}
          </div>
        </div>

        {/* AI-Generated Insights */}
        <div className="scai-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-blue-400" />
              <h2 className="text-sm font-semibold text-white">
                AI Cognitive Insights
              </h2>
            </div>
            <span className="text-[11px] font-medium text-amber-300">
              {isMock ? 'Simulated Demo' : 'Live AI'}
            </span>
          </div>
          <div className="space-y-3">
            {aiInsights.map((insight) => (
              <div
                key={insight.id}
                className="rounded-lg border border-blue-500/20 bg-gradient-to-br from-[#0c1a36] to-[#081020] p-3"
              >
                <p className="text-xs font-semibold text-blue-300">
                  {insight.title}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-slate-300">
                  {insight.summary}
                </p>
              </div>
            ))}
            <Link
              to="/recommendations"
              className="scai-btn-secondary w-full justify-center text-xs"
            >
              Review {pendingRecommendations} Pending Approvals
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
