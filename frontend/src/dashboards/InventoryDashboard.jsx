import { AlertTriangle, Boxes, CheckCircle2, XCircle } from 'lucide-react';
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

export default function InventoryDashboard({ inventory = [] }) {
  const totalUnits = inventory.reduce((sum, item) => sum + (item.stock || 0), 0);
  const availableItems = inventory.filter((i) => i.status === 'In Stock').length;
  const lowStockItems = inventory.filter((i) => i.status === 'Low Stock').length;
  const outOfStockItems = inventory.filter((i) => i.status === 'Out of Stock').length;

  const chartData = inventory.map((item) => ({
    sku: item.sku,
    stock: item.stock,
    reorderPoint: item.reorderPoint,
  }));

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Inventory Units"
          value={totalUnits.toLocaleString()}
          subtitle={`${inventory.length} managed SKUs`}
          icon={Boxes}
          accent="blue"
        />
        <StatCard
          title="Available Stock SKUs"
          value={availableItems}
          subtitle="Healthy buffer levels"
          icon={CheckCircle2}
          accent="emerald"
        />
        <StatCard
          title="Low-Stock Alerts"
          value={lowStockItems}
          subtitle="Below reorder threshold"
          icon={AlertTriangle}
          accent="amber"
        />
        <StatCard
          title="Out-of-Stock Products"
          value={outOfStockItems}
          subtitle="Immediate replenishment needed"
          icon={XCircle}
          accent="rose"
        />
      </div>

      <div className="scai-card p-5">
        <h2 className="mb-4 text-sm font-semibold text-white">
          Warehouse Stock Levels vs. Reorder Points
        </h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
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
              <Bar dataKey="stock" name="Available Stock" fill="#3b82f6" radius={[4, 4, 0, 0]} />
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
    </div>
  );
}
