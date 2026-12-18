import { AlertTriangle, Eye, Search } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import DataTable from '../components/DataTable';
import Header from '../components/Header';
import Loading from '../components/Loading';
import Modal from '../components/Modal';
import StatusBadge from '../components/StatusBadge';
import SupplierDashboard from '../dashboards/SupplierDashboard';
import { getSuppliers } from '../services/supplierService';

export default function SupplierManagement() {
  const [suppliers, setSuppliers] = useState([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [riskFilter, setRiskFilter] = useState('All');
  const [selected, setSelected] = useState(null);

  const loadSuppliers = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await getSuppliers();
      setSuppliers(res.data);
      setIsMock(res.isMock);
    } catch (err) {
      setError(err?.message || 'Failed to load supplier analytics from backend.');
      setSuppliers([]);
      setIsMock(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSuppliers();
  }, [loadSuppliers]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return suppliers.filter((s) => {
      const matchRisk = riskFilter === 'All' || s.riskLevel === riskFilter;
      const matchQ =
        !q ||
        s.name.toLowerCase().includes(q) ||
        s.region.toLowerCase().includes(q) ||
        s.category.toLowerCase().includes(q);
      return matchRisk && matchQ;
    });
  }, [suppliers, search, riskFilter]);

  const columns = [
    {
      key: 'name',
      label: 'Supplier',
      sortable: true,
      render: (row) => (
        <div>
          <p className="font-semibold text-white">{row.name}</p>
          <p className="text-xs text-slate-400">
            {row.id} • {row.category}
          </p>
        </div>
      ),
    },
    { key: 'region', label: 'Region', sortable: true },
    {
      key: 'performanceScore',
      label: 'Performance',
      sortable: true,
      render: (row) => (
        <span className="font-semibold text-blue-300">{row.performanceScore}%</span>
      ),
    },
    {
      key: 'deliveryReliability',
      label: 'Delivery Reliability',
      sortable: true,
      render: (row) => `${row.deliveryReliability}%`,
    },
    {
      key: 'orderFulfillment',
      label: 'Order Fulfillment',
      sortable: true,
      render: (row) => `${row.orderFulfillment}%`,
    },
    {
      key: 'riskLevel',
      label: 'Risk',
      sortable: true,
      render: (row) => <StatusBadge status={row.riskLevel} />,
    },
    {
      key: 'actions',
      label: 'Details',
      render: (row) => (
        <button
          type="button"
          onClick={() => setSelected(row)}
          className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-[#0d1930] px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"
        >
          <Eye className="h-3.5 w-3.5" />
          Inspect
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <Header
        title="Supplier Performance & Risk"
        subtitle="Evaluate partner SLA reliability, fulfillment ratios, and regional risk exposure."
        isMock={isMock}
      />

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <Loading message="Loading supplier analytics..." />
      ) : (
        <>
          <SupplierDashboard suppliers={suppliers} />

          <div className="scai-card flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search supplier name, region, or category..."
                className="scai-input pl-9"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {['All', 'Low', 'Medium', 'High'].map((risk) => (
                <button
                  key={risk}
                  type="button"
                  onClick={() => setRiskFilter(risk)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                    riskFilter === risk
                      ? 'bg-blue-600 text-white'
                      : 'bg-[#081020] text-slate-400 border border-slate-800 hover:text-slate-200'
                  }`}
                >
                  {risk === 'All' ? 'All Risk Tiers' : `${risk} Risk`}
                </button>
              ))}
            </div>
          </div>

          <DataTable
            columns={columns}
            data={filtered}
            onRowClick={(row) => setSelected(row)}
          />
        </>
      )}

      <Modal
        isOpen={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={`Supplier Profile — ${selected?.name || ''}`}
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#081020] p-3.5">
              <div>
                <p className="font-semibold text-white">{selected.name}</p>
                <p className="text-xs text-slate-400">
                  {selected.region} • {selected.category}
                </p>
              </div>
              <StatusBadge status={selected.riskLevel} />
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
                <p className="text-slate-400">Performance Score</p>
                <p className="mt-1 text-lg font-bold text-blue-300">
                  {selected.performanceScore}%
                </p>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
                <p className="text-slate-400">Delivery Reliability</p>
                <p className="mt-1 text-lg font-bold text-emerald-300">
                  {selected.deliveryReliability}%
                </p>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
                <p className="text-slate-400">Order Fulfillment</p>
                <p className="mt-1 text-lg font-bold text-white">
                  {selected.orderFulfillment}%
                </p>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#081020] p-3">
                <p className="text-slate-400">Avg Lead Time</p>
                <p className="mt-1 text-lg font-bold text-white">
                  {selected.leadTimeDays} days ({selected.activeContracts} contracts)
                </p>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
