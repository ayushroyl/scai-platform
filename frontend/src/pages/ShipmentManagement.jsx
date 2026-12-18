import { AlertTriangle, Eye, MapPin, Plus, Search, Truck } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import DataTable from '../components/DataTable';
import Header from '../components/Header';
import LiveTrackingPanel from '../components/LiveTrackingPanel';
import Loading from '../components/Loading';
import Modal from '../components/Modal';
import ShipmentMap from '../components/ShipmentMap';
import StatusBadge from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import { KARNATAKA_CITIES } from '../services/osmService';
import {
  assignShipmentDriver,
  createShipment,
  getShipments,
  listDrivers,
  updateShipmentStatus,
} from '../services/shipmentService';

const STATUS_OPTIONS = ['All', 'Pending', 'In Transit', 'Delivered', 'Delayed'];

export default function ShipmentManagement() {
  const { user } = useAuth();
  const canAssignDriver = user?.role === 'admin' || user?.role === 'operator';
  const [shipments, setShipments] = useState([]);
  const [drivers, setDrivers] = useState([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');

  const [selectedShipment, setSelectedShipment] = useState(null);
  const [mapShipment, setMapShipment] = useState(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState('');
  const [form, setForm] = useState({
    origin: KARNATAKA_CITIES[0].name,
    destination: KARNATAKA_CITIES[1].name,
    transportAgent: '',
    assignedDriverId: '',
    expectedDelivery: '',
    cargo: '',
    carrierMode: 'Ground Freight',
    status: 'Pending',
  });

  const loadShipments = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await getShipments();
      setShipments(res.data);
      setIsMock(res.isMock);
    } catch (err) {
      setError(err?.message || 'Failed to load shipments from backend.');
      setShipments([]);
      setIsMock(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadShipments();
    if (canAssignDriver) {
      listDrivers().then(setDrivers).catch(() => setDrivers([]));
    }
  }, [loadShipments, canAssignDriver]);

  async function handleAssignDriver(trackingId, driverIdValue) {
    const driverId = driverIdValue ? Number(driverIdValue) : null;
    try {
      const updated = await assignShipmentDriver(trackingId, driverId);
      setShipments((prev) => prev.map((s) => (s.id === trackingId ? { ...s, ...updated } : s)));
      if (selectedShipment?.id === trackingId) {
        setSelectedShipment((prev) => ({ ...prev, ...updated }));
      }
      if (mapShipment?.id === trackingId) {
        setMapShipment((prev) => ({ ...prev, ...updated }));
      }
    } catch (err) {
      setError(err?.message || 'Failed to assign driver.');
    }
  }

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return shipments.filter((s) => {
      const matchesStatus = statusFilter === 'All' || s.status === statusFilter;
      const matchesQuery =
        !q ||
        s.id.toLowerCase().includes(q) ||
        s.origin.toLowerCase().includes(q) ||
        s.destination.toLowerCase().includes(q) ||
        s.transportAgent.toLowerCase().includes(q);
      return matchesStatus && matchesQuery;
    });
  }, [shipments, search, statusFilter]);

  async function handleStatusChange(id, newStatus) {
    setError('');
    try {
      const res = await updateShipmentStatus(id, newStatus);
      setShipments((prev) =>
        prev.map((s) => (s.id === id ? { ...s, ...res.data } : s))
      );
      if (selectedShipment?.id === id) {
        setSelectedShipment((prev) => ({ ...prev, ...res.data }));
      }
      if (mapShipment?.id === id) {
        setMapShipment((prev) => ({ ...prev, ...res.data }));
      }
    } catch (err) {
      setError(err?.message || 'Failed to update shipment status.');
    }
  }

  async function handleCreateSubmit(e) {
    e.preventDefault();
    setFormError('');
    if (!form.origin.trim() || !form.destination.trim() || !form.transportAgent.trim() || !form.expectedDelivery) {
      setFormError('Origin, destination, transport agent, and expected delivery date are required.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await createShipment(form);
      setShipments((prev) => {
        const exists = prev.some((s) => s.id === res.data.id);
        return exists ? prev : [res.data, ...prev];
      });
      setMapShipment(res.data);
      setCreateOpen(false);
      setForm({
        origin: KARNATAKA_CITIES[0].name,
        destination: KARNATAKA_CITIES[1].name,
        transportAgent: '',
        expectedDelivery: '',
        cargo: '',
        carrierMode: 'Ground Freight',
        status: 'Pending',
      });
    } catch (err) {
      setFormError(err?.message || 'Failed to create shipment.');
    } finally {
      setSubmitting(false);
    }
  }

  const columns = [
    {
      key: 'id',
      label: 'Shipment ID',
      sortable: true,
      render: (row) => (
        <span className="font-semibold text-blue-300">{row.id}</span>
      ),
    },
    {
      key: 'origin',
      label: 'Route',
      render: (row) => (
        <div>
          <p className="font-medium text-white">
            {row.origin} → {row.destination}
          </p>
          <p className="text-xs text-slate-400">{row.carrierMode}</p>
        </div>
      ),
    },
    { key: 'transportAgent', label: 'Transport Agent', sortable: true },
    {
      key: 'status',
      label: 'Status',
      sortable: true,
      render: (row) => <StatusBadge status={row.status} />,
    },
    { key: 'expectedDelivery', label: 'Expected Delivery', sortable: true },
    {
      key: 'delayHours',
      label: 'Delay Indicator',
      sortable: true,
      render: (row) =>
        row.delayed || row.delayHours > 0 ? (
          <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-400">
            <AlertTriangle className="h-3.5 w-3.5" />
            +{row.delayHours || 8} hrs
          </span>
        ) : (
          <span className="text-xs text-emerald-400">On Schedule</span>
        ),
    },
    {
      key: 'actions',
      label: 'Actions',
      render: (row) => (
        <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
          <select
            aria-label={`Update status for ${row.id}`}
            value={row.status}
            onChange={(e) => handleStatusChange(row.id, e.target.value)}
            className="rounded-md border border-slate-700 bg-[#081020] px-2 py-1 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            {STATUS_OPTIONS.filter((s) => s !== 'All').map((opt) => (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => {
              setMapShipment(row);
              setSelectedShipment(row);
            }}
            className="rounded-md border border-slate-700 bg-[#0d1930] p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
            title="View details & route on map"
          >
            <Eye className="h-3.5 w-3.5" />
          </button>
        </div>
      ),
    },
  ];

  return (
    <div>
      <Header
        title="Shipment Management"
        subtitle="Operator view: set warehouse origin hubs, dispatch corridors (e.g. Bengaluru → Mangaluru), and update transit status. Customers track delivery stages on their portal."
        isMock={isMock}
        actions={
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="scai-btn-primary"
          >
            <Plus className="h-4 w-4" />
            Create Shipment
          </button>
        }
      />

      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {/* Search & Filter Bar */}
      <div className="scai-card mb-6 flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ID, origin, destination, or agent..."
            className="scai-input pl-9"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {STATUS_OPTIONS.map((status) => (
            <button
              key={status}
              type="button"
              onClick={() => setStatusFilter(status)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                statusFilter === status
                  ? 'bg-blue-600 text-white'
                  : 'bg-[#081020] text-slate-400 border border-slate-800 hover:text-slate-200'
              }`}
            >
              {status}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <Loading message="Loading shipments..." />
      ) : (
        <>
          <ShipmentMap
            shipments={filtered}
            selectedShipment={mapShipment}
            onSelectShipment={(shp) => setMapShipment(shp)}
            onOpenDetails={(shp) => setSelectedShipment(shp)}
            onUsePickedLocation={(point) => {
              setForm((prev) => ({
                ...prev,
                destination: point.label,
              }));
              setCreateOpen(true);
            }}
          />
          <DataTable
            columns={columns}
            data={filtered}
            onRowClick={(row) => {
              setMapShipment(row);
              setSelectedShipment(row);
            }}
            emptyMessage="No shipments match your current search or filter."
          />
          {(mapShipment || filtered[0]) && (
            <div className="mt-6">
              <LiveTrackingPanel
                shipment={mapShipment || filtered[0]}
                canShareGps
                onShipmentUpdated={loadShipments}
              />
            </div>
          )}
        </>
      )}

      {/* Shipment Details Modal */}
      <Modal
        isOpen={Boolean(selectedShipment)}
        onClose={() => setSelectedShipment(null)}
        title={`Shipment Details — ${selectedShipment?.id || ''}`}
      >
        {selectedShipment && (
          <div className="space-y-4 text-sm">
            <div className="flex items-center justify-between rounded-lg bg-[#081020] p-3.5 border border-slate-800">
              <div className="flex items-center gap-2.5">
                <Truck className="h-5 w-5 text-blue-400" />
                <div>
                  <p className="font-semibold text-white">
                    {selectedShipment.origin} → {selectedShipment.destination}
                  </p>
                  <p className="text-xs text-slate-400">
                    {selectedShipment.carrierMode} • {selectedShipment.transportAgent}
                  </p>
                </div>
              </div>
              <StatusBadge status={selectedShipment.status} />
            </div>

            <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
              <div className="rounded-lg bg-[#081020] p-3 border border-slate-800">
                <p className="text-slate-400">Cargo Manifest</p>
                <p className="mt-1 font-medium text-white">{selectedShipment.cargo}</p>
              </div>
              <div className="rounded-lg bg-[#081020] p-3 border border-slate-800">
                <p className="text-slate-400">Expected Delivery</p>
                <p className="mt-1 font-medium text-white">
                  {selectedShipment.expectedDelivery}
                </p>
              </div>
              <div className="rounded-lg bg-[#081020] p-3 border border-slate-800">
                <p className="text-slate-400 flex items-center gap-1">
                  <MapPin className="h-3 w-3 text-blue-400" />
                  {selectedShipment.hasLiveGps
                    ? 'Live GPS Location'
                    : 'Last Reported Location'}
                </p>
                <p className="mt-1 font-medium text-white">
                  {selectedShipment.currentLocation || 'Unavailable'}
                </p>
                {selectedShipment.lastReportedAt && (
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {selectedShipment.lastReportedAt}
                  </p>
                )}
              </div>
            </div>

            <div>
              <div className="mb-1 flex justify-between text-xs text-slate-400">
                <span>Transit Completion</span>
                <span>{selectedShipment.progress ?? 50}%</span>
              </div>
              <div className="h-2 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-blue-500 to-indigo-500"
                  style={{ width: `${selectedShipment.progress ?? 50}%` }}
                />
              </div>
            </div>

            {canAssignDriver && (
              <div className="flex items-center justify-between pt-2 border-t border-slate-800 gap-3">
                <span className="text-xs text-slate-400">Assigned Driver:</span>
                <select
                  value={selectedShipment.assigned_driver_id || ''}
                  onChange={(e) => handleAssignDriver(selectedShipment.id, e.target.value)}
                  className="rounded-md border border-slate-700 bg-[#081020] px-2.5 py-1 text-xs text-slate-200 focus:border-blue-500 focus:outline-none"
                >
                  <option value="">Unassigned</option>
                  {drivers.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.username} (#{d.id})
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="flex items-center justify-between pt-2 border-t border-slate-800">
              <span className="text-xs text-slate-400">Update Status:</span>
              <div className="flex gap-2">
                {['Pending', 'In Transit', 'Delayed', 'Delivered'].map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => handleStatusChange(selectedShipment.id, st)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium border transition-colors ${
                      selectedShipment.status === st
                        ? 'border-blue-500 bg-blue-600/20 text-blue-300'
                        : 'border-slate-700 bg-[#081020] text-slate-300 hover:bg-slate-800'
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}
      </Modal>

      {/* Create Shipment Modal */}
      <Modal
        isOpen={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create New Shipment"
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          {formError && (
            <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-300">
              {formError}
            </p>
          )}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-300">Origin</label>
              <select
                value={form.origin}
                onChange={(e) => setForm({ ...form, origin: e.target.value })}
                className="scai-input"
                required
              >
                <option value="" disabled>
                  Select Origin City
                </option>
                {KARNATAKA_CITIES.map((city) => (
                  <option key={city.name} value={city.name}>
                    {city.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">Destination</label>
              <select
                value={form.destination}
                onChange={(e) => setForm({ ...form, destination: e.target.value })}
                className="scai-input"
                required
              >
                <option value="" disabled>
                  Select Destination City
                </option>
                {KARNATAKA_CITIES.map((city) => (
                  <option key={city.name} value={city.name}>
                    {city.name}
                  </option>
                ))}
                {form.destination &&
                  !KARNATAKA_CITIES.some((c) => c.name === form.destination) && (
                    <option value={form.destination}>{form.destination}</option>
                  )}
              </select>
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Assign Driver Account
              </label>
              <select
                value={form.assignedDriverId}
                onChange={(e) => {
                  const nextId = e.target.value;
                  const drv = drivers.find((d) => String(d.id) === nextId);
                  setForm((prev) => ({
                    ...prev,
                    assignedDriverId: nextId,
                    transportAgent: prev.transportAgent || (drv ? drv.username : ''),
                  }));
                }}
                className="scai-input"
              >
                <option value="">Unassigned (assign later)</option>
                {drivers.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.username} (#{d.id})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Assigned Transport Agent
              </label>
              <input
                type="text"
                value={form.transportAgent}
                onChange={(e) => setForm({ ...form, transportAgent: e.target.value })}
                placeholder="e.g. Pacific Carrier A9"
                className="scai-input"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Expected Delivery Date
              </label>
              <input
                type="date"
                value={form.expectedDelivery}
                onChange={(e) => setForm({ ...form, expectedDelivery: e.target.value })}
                className="scai-input"
                required
              />
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-300">Cargo Description</label>
              <input
                type="text"
                value={form.cargo}
                onChange={(e) => setForm({ ...form, cargo: e.target.value })}
                placeholder="e.g. Industrial Sensors"
                className="scai-input"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">Carrier Mode</label>
              <select
                value={form.carrierMode}
                onChange={(e) => setForm({ ...form, carrierMode: e.target.value })}
                className="scai-input"
              >
                <option value="Ocean Freight">Ocean Freight</option>
                <option value="Air Freight">Air Freight</option>
                <option value="Ground Freight">Ground Freight</option>
                <option value="Air + Rail">Air + Rail</option>
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="scai-btn-secondary"
            >
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="scai-btn-primary">
              {submitting ? 'Saving...' : 'Create Shipment'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
