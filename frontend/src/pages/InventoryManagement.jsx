import { AlertTriangle, Edit3, Plus, Search } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import DataTable from '../components/DataTable';
import Header from '../components/Header';
import Loading from '../components/Loading';
import Modal from '../components/Modal';
import StatusBadge from '../components/StatusBadge';
import InventoryDashboard from '../dashboards/InventoryDashboard';
import {
  addInventoryItem,
  getInventory,
  updateInventoryItem,
} from '../services/inventoryService';

export default function InventoryManagement() {
  const [inventory, setInventory] = useState([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  const [warehouseFilter, setWarehouseFilter] = useState('All');

  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState(null);
  const [form, setForm] = useState({
    sku: '',
    name: '',
    category: 'Semiconductors',
    warehouse: 'WH-West (Los Angeles)',
    stock: '',
    reorderPoint: '',
    unitCost: '',
  });

  const loadInventory = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await getInventory();
      setInventory(res.data);
      setIsMock(res.isMock);
    } catch (err) {
      setError(err?.message || 'Failed to load inventory from backend.');
      setInventory([]);
      setIsMock(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadInventory();
  }, [loadInventory]);

  const warehouses = useMemo(
    () => ['All', ...new Set(inventory.map((i) => i.warehouse))],
    [inventory]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return inventory.filter((item) => {
      const matchStatus = statusFilter === 'All' || item.status === statusFilter;
      const matchWh = warehouseFilter === 'All' || item.warehouse === warehouseFilter;
      const matchQ =
        !q ||
        item.sku.toLowerCase().includes(q) ||
        item.name.toLowerCase().includes(q) ||
        item.warehouse.toLowerCase().includes(q);
      return matchStatus && matchWh && matchQ;
    });
  }, [inventory, search, statusFilter, warehouseFilter]);

  function openAdd() {
    setEditingItem(null);
    setForm({
      sku: '',
      name: '',
      category: 'Semiconductors',
      warehouse: 'WH-West (Los Angeles)',
      stock: '',
      reorderPoint: '250',
      unitCost: '45',
    });
    setModalOpen(true);
  }

  function openEdit(item) {
    setEditingItem(item);
    setForm({
      sku: item.sku,
      name: item.name,
      category: item.category,
      warehouse: item.warehouse,
      stock: String(item.stock),
      reorderPoint: String(item.reorderPoint),
      unitCost: String(item.unitCost),
    });
    setModalOpen(true);
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    try {
      if (editingItem) {
        const res = await updateInventoryItem(editingItem.id, {
          ...form,
          stock: Number(form.stock),
          reorderPoint: Number(form.reorderPoint),
          unitCost: Number(form.unitCost),
        });
        setInventory((prev) =>
          prev.map((i) => (i.id === editingItem.id ? { ...i, ...res.data } : i))
        );
      } else {
        const res = await addInventoryItem(form);
        setInventory((prev) => {
          const exists = prev.some((i) => i.id === res.data.id);
          return exists ? prev : [res.data, ...prev];
        });
      }
      setModalOpen(false);
    } catch (err) {
      setError(err?.message || 'Failed to save inventory item.');
    }
  }

  const columns = [
    {
      key: 'sku',
      label: 'SKU',
      sortable: true,
      render: (row) => <span className="font-mono text-xs text-blue-300">{row.sku}</span>,
    },
    {
      key: 'name',
      label: 'Product Name',
      sortable: true,
      render: (row) => (
        <div>
          <p className="font-medium text-white">{row.name}</p>
          <p className="text-xs text-slate-400">{row.category}</p>
        </div>
      ),
    },
    { key: 'warehouse', label: 'Warehouse', sortable: true },
    {
      key: 'stock',
      label: 'Stock Level',
      sortable: true,
      render: (row) => {
        const ratio = row.reorderPoint
          ? Math.min(100, Math.round((row.stock / (row.reorderPoint * 2)) * 100))
          : 100;
        return (
          <div className="w-36">
            <div className="flex justify-between text-xs mb-1">
              <span className="font-semibold text-white">
                {row.stock.toLocaleString()}
              </span>
              <span className="text-slate-400">Min {row.reorderPoint}</span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
              <div
                className={`h-full ${
                  row.status === 'Out of Stock'
                    ? 'bg-rose-500'
                    : row.status === 'Low Stock'
                    ? 'bg-amber-500'
                    : 'bg-emerald-500'
                }`}
                style={{ width: `${ratio}%` }}
              />
            </div>
          </div>
        );
      },
    },
    {
      key: 'status',
      label: 'Status',
      sortable: true,
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: 'actions',
      label: 'Actions',
      render: (row) => (
        <button
          type="button"
          onClick={() => openEdit(row)}
          className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-[#0d1930] px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"
        >
          <Edit3 className="h-3.5 w-3.5" />
          Update
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <Header
        title="Inventory Management"
        subtitle="Monitor warehouse stock levels, low-stock alerts, and replenish SKUs."
        isMock={isMock}
        actions={
          <button type="button" onClick={openAdd} className="scai-btn-primary">
            <Plus className="h-4 w-4" />
            Add Inventory SKU
          </button>
        }
      />

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <Loading message="Loading inventory telemetry..." />
      ) : (
        <>
          <InventoryDashboard inventory={inventory} />

          <div className="scai-card flex flex-col gap-3 p-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search SKU, product name, or warehouse..."
                className="scai-input pl-9"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={warehouseFilter}
                onChange={(e) => setWarehouseFilter(e.target.value)}
                className="scai-input w-auto"
              >
                {warehouses.map((wh) => (
                  <option key={wh} value={wh}>
                    {wh === 'All' ? 'All Warehouses' : wh}
                  </option>
                ))}
              </select>
              {['All', 'In Stock', 'Low Stock', 'Out of Stock'].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                    statusFilter === st
                      ? 'bg-blue-600 text-white'
                      : 'bg-[#081020] text-slate-400 border border-slate-800 hover:text-slate-200'
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>
          </div>

          <DataTable columns={columns} data={filtered} />
        </>
      )}

      <Modal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingItem ? `Update SKU — ${editingItem.sku}` : 'Add Inventory Item'}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-300">SKU Code</label>
              <input
                type="text"
                value={form.sku}
                onChange={(e) => setForm({ ...form, sku: e.target.value })}
                className="scai-input"
                placeholder="e.g. SNS-IR-500"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">Category</label>
              <input
                type="text"
                value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
                className="scai-input"
                required
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-300">Product Name</label>
            <input
              type="text"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="scai-input"
              required
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-300">Warehouse</label>
            <input
              type="text"
              value={form.warehouse}
              onChange={(e) => setForm({ ...form, warehouse: e.target.value })}
              className="scai-input"
              required
            />
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-300">Stock Qty</label>
              <input
                type="number"
                min="0"
                value={form.stock}
                onChange={(e) => setForm({ ...form, stock: e.target.value })}
                className="scai-input"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">Reorder Point</label>
              <input
                type="number"
                min="0"
                value={form.reorderPoint}
                onChange={(e) => setForm({ ...form, reorderPoint: e.target.value })}
                className="scai-input"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">Unit Cost ($)</label>
              <input
                type="number"
                min="0"
                step="0.01"
                value={form.unitCost}
                onChange={(e) => setForm({ ...form, unitCost: e.target.value })}
                className="scai-input"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="scai-btn-secondary"
            >
              Cancel
            </button>
            <button type="submit" className="scai-btn-primary">
              {editingItem ? 'Save Changes' : 'Add SKU'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
