import { useCallback, useEffect, useState } from 'react';
import {
  Bell,
  Boxes,
  CheckCircle2,
  RefreshCw,
  Store,
  Truck,
  XCircle,
} from 'lucide-react';
import LiveTrackingPanel from '../components/LiveTrackingPanel';
import StatusBadge from '../components/StatusBadge';
import api from '../services/api';
import { getShipments } from '../services/shipmentService';
import { subscribeRealtimeEvents } from '../services/websocketService';

export default function DistributorPortal() {
  const [profile, setProfile] = useState(null);
  const [inventory, setInventory] = useState([]);
  const [requests, setRequests] = useState([]);
  const [shipments, setShipments] = useState([]);
  const [trackedShipment, setTrackedShipment] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [responseInputs, setResponseInputs] = useState({});
  const [stockForm, setStockForm] = useState({
    product_id: '',
    physical_stock: '',
    damaged_stock: '0',
    lead_time_days: '2',
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [banner, setBanner] = useState('');

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [meRes, invRes, reqRes, notifRes, shipRes] = await Promise.all([
        api.get('/distributor/me'),
        api.get('/distributor/me/inventory'),
        api.get('/distributor/me/sourcing-requests'),
        api.get('/notifications/distributor'),
        getShipments().catch(() => ({ data: [] })),
      ]);
      setProfile(meRes.data);
      setInventory(invRes.data || []);
      setRequests(reqRes.data || []);
      setNotifications(notifRes.data || []);
      setShipments(shipRes.data || []);
    } catch (err) {
      setError(
        err?.response?.data?.detail ||
          'No partner distributor profile linked to this account.'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
    return subscribeRealtimeEvents((ev) => {
      if (ev.event === 'notification' || ev.event === 'resync') {
        loadAll();
      }
    });
  }, [loadAll]);

  const handleUpdateStock = async (e) => {
    e.preventDefault();
    setError('');
    setBanner('');
    try {
      await api.put('/distributor/me/inventory', {
        product_id: Number(stockForm.product_id),
        physical_stock: Number(stockForm.physical_stock),
        damaged_stock: Number(stockForm.damaged_stock || 0),
        lead_time_days: Number(stockForm.lead_time_days || 2),
      });
      setBanner('Distributor stock updated transactionally.');
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to update distributor stock.');
    }
  };

  const handleRespond = async (requestId, action, requestedQty) => {
    const custom = responseInputs[requestId] || {};
    const acceptedQty = Number(custom.accepted_qty ?? requestedQty);
    const reason = (custom.reason || '').trim() || 'Rejected by partner distributor';
    if (action === 'accept' && (!Number.isFinite(acceptedQty) || acceptedQty <= 0 || acceptedQty > requestedQty)) {
      setError(`Accepted quantity must be between 1 and ${requestedQty}.`);
      return;
    }
    if (!window.confirm(`Confirm ${action} for sourcing request #${requestId}?`)) return;
    setError('');
    setBanner('');
    try {
      if (action === 'accept') {
        await api.post(`/distributor/me/sourcing-requests/${requestId}/accept`, {
          accepted_qty: acceptedQty,
        });
        setBanner(`Request #${requestId} accepted (${acceptedQty} units) and stock reserved atomically.`);
      } else {
        await api.post(`/distributor/me/sourcing-requests/${requestId}/reject`, {
          reason,
        });
        setBanner(`Request #${requestId} rejected.`);
      }
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || `Failed to ${action} request.`);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-white">
            <Store className="h-6 w-6 text-blue-400" />
            Partner Distributor Portal
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Manage your own warehouse inventory, backup sourcing requests, and fulfilment notifications.
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/80 px-3.5 py-2 text-sm text-slate-200 hover:bg-slate-700"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {banner && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {banner}
        </div>
      )}

      {profile && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs text-slate-400">Distributor</span>
            <p className="mt-1 font-semibold text-white">{profile.name}</p>
            <p className="text-xs text-slate-400">{profile.distributor_code}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs text-slate-400">Partnership Status</span>
            <div className="mt-1">
              <StatusBadge variant={profile.partnership_status === 'ACTIVE' ? 'success' : 'warning'}>
                {profile.partnership_status}
              </StatusBadge>
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs text-slate-400">Reliability Score</span>
            <p className="mt-1 text-xl font-bold text-emerald-400">
              {Math.round(Number(profile.reliability_score || 0) * 100)}%
            </p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs text-slate-400">Open Requests</span>
            <p className="mt-1 text-xl font-bold text-blue-300">
              {requests.filter((r) => r.status === 'PENDING_APPROVAL').length}
            </p>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Own Inventory & Stock Update */}
        <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-5 space-y-4">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Boxes className="h-5 w-5 text-blue-400" />
            Own Product Inventory
          </h2>
          {inventory.length === 0 ? (
            <p className="text-xs text-slate-400">No inventory lines registered yet.</p>
          ) : (
            <div className="space-y-2 text-xs">
              {inventory.map((inv) => (
                <div
                  key={inv.id}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/60 p-3"
                >
                  <div>
                    <p className="font-semibold text-white">Product #{inv.product_id}</p>
                    <p className="text-slate-400">
                      Physical: {inv.physical_stock} · Reserved: {inv.reserved_stock} · Damaged:{' '}
                      {inv.damaged_stock}
                    </p>
                  </div>
                  <span className="font-bold text-emerald-400">Avail: {inv.available_stock}</span>
                </div>
              ))}
            </div>
          )}

          <form onSubmit={handleUpdateStock} className="space-y-3 border-t border-slate-800 pt-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Update Stock Levels
            </h3>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="number"
                required
                min="1"
                placeholder="Product ID *"
                value={stockForm.product_id}
                onChange={(e) => setStockForm({ ...stockForm, product_id: e.target.value })}
                className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
              <input
                type="number"
                required
                min="0"
                placeholder="Physical Stock *"
                value={stockForm.physical_stock}
                onChange={(e) => setStockForm({ ...stockForm, physical_stock: e.target.value })}
                className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
              <input
                type="number"
                min="0"
                placeholder="Damaged Stock"
                value={stockForm.damaged_stock}
                onChange={(e) => setStockForm({ ...stockForm, damaged_stock: e.target.value })}
                className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
              <input
                type="number"
                min="1"
                placeholder="Lead Time (days)"
                value={stockForm.lead_time_days}
                onChange={(e) => setStockForm({ ...stockForm, lead_time_days: e.target.value })}
                className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
            </div>
            <button
              type="submit"
              className="rounded-lg bg-blue-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-blue-500"
            >
              Save Stock Update
            </button>
          </form>
        </div>

        {/* Incoming Backup Sourcing Requests */}
        <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-5 space-y-4">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Truck className="h-5 w-5 text-emerald-400" />
            Backup Sourcing Requests
          </h2>
          {requests.length === 0 ? (
            <p className="text-xs text-slate-400">No backup sourcing requests assigned to you.</p>
          ) : (
            <div className="space-y-3 text-xs">
              {requests.map((r) => (
                <div
                  key={r.id}
                  className="space-y-2 rounded-lg border border-slate-800 bg-slate-900/60 p-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">{r.request_code}</span>
                    <StatusBadge
                      variant={
                        r.status === 'RESERVED'
                          ? 'success'
                          : r.status === 'REJECTED'
                          ? 'danger'
                          : 'warning'
                      }
                    >
                      {r.status}
                    </StatusBadge>
                  </div>
                  <p className="text-slate-400">
                    Requested: {r.requested_qty} · Allocated: {r.allocated_qty}
                    {r.rejection_reason ? ` · Reason: ${r.rejection_reason}` : ''}
                  </p>
                  {r.status === 'PENDING_APPROVAL' && (
                    <p className="text-[11px] text-amber-300">
                      Awaiting operator/admin approval before you can accept or reject this request.
                    </p>
                  )}
                  {r.status === 'SENT_TO_DISTRIBUTOR' && (
                    <div className="space-y-2 pt-1">
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <input
                          type="number"
                          min={1}
                          max={r.requested_qty}
                          value={responseInputs[r.id]?.accepted_qty ?? r.requested_qty}
                          onChange={(e) =>
                            setResponseInputs((prev) => ({
                              ...prev,
                              [r.id]: { ...prev[r.id], accepted_qty: e.target.value },
                            }))
                          }
                          placeholder="Confirm qty"
                          className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
                        />
                        <input
                          type="text"
                          value={responseInputs[r.id]?.reason ?? ''}
                          onChange={(e) =>
                            setResponseInputs((prev) => ({
                              ...prev,
                              [r.id]: { ...prev[r.id], reason: e.target.value },
                            }))
                          }
                          placeholder="Rejection reason (if rejecting)"
                          className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
                        />
                      </div>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => handleRespond(r.id, 'accept', r.requested_qty)}
                          className="inline-flex items-center gap-1 rounded bg-emerald-600/25 px-3 py-1 text-emerald-300 hover:bg-emerald-600/40"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Accept & Reserve
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRespond(r.id, 'reject', r.requested_qty)}
                          className="inline-flex items-center gap-1 rounded bg-rose-600/25 px-3 py-1 text-rose-300 hover:bg-rose-600/40"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="border-t border-slate-800 pt-4 space-y-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
              <Truck className="h-3.5 w-3.5 text-blue-400" />
              Assigned Replacement Shipments ({shipments.length})
            </h3>
            {shipments.length === 0 ? (
              <p className="text-xs text-slate-400">No replacement shipments assigned yet.</p>
            ) : (
              shipments.map((s) => (
                <div key={s.id} className="rounded border border-slate-800 bg-slate-900/40 p-2 text-xs flex items-center justify-between gap-2">
                  <div>
                    <p className="font-medium text-white">
                      {s.id} · {s.status}
                    </p>
                    <p className="text-slate-400">
                      {s.origin} → {s.destination} ({s.quantity} units)
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setTrackedShipment((prev) => (prev?.id === s.id ? null : s))}
                    className="rounded bg-blue-600/20 px-2.5 py-1 text-[11px] font-medium text-blue-300 hover:bg-blue-600/35"
                  >
                    {trackedShipment?.id === s.id ? 'Hide Map' : 'Track'}
                  </button>
                </div>
              ))
            )}
          </div>

          <div className="border-t border-slate-800 pt-4 space-y-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
              <Bell className="h-3.5 w-3.5 text-blue-400" />
              Distributor Notifications
            </h3>
            {notifications.length === 0 ? (
              <p className="text-xs text-slate-400">No distributor notifications yet.</p>
            ) : (
              notifications.slice(0, 5).map((n) => (
                <div key={n.id} className="rounded border border-slate-800 bg-slate-900/40 p-2 text-xs">
                  <p className="font-medium text-white">{n.title}</p>
                  <p className="text-slate-400">{n.message}</p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {trackedShipment && (
        <LiveTrackingPanel
          shipment={trackedShipment}
          onShipmentUpdated={loadAll}
        />
      )}
    </div>
  );
}
