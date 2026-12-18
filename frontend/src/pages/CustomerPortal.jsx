import { useCallback, useEffect, useState } from 'react';
import {
  Bell,
  CheckCircle2,
  Navigation,
  Package,
  RefreshCw,
  ShoppingBag,
  ShoppingCart,
  Trash2,
  Truck,
  XCircle,
} from 'lucide-react';
import LiveNavigationDemo from '../components/LiveNavigationDemo';
import LiveTrackingPanel from '../components/LiveTrackingPanel';
import StatusBadge from '../components/StatusBadge';
import api from '../services/api';
import { listNotifications } from '../services/notificationService';
import { KARNATAKA_CITIES } from '../services/osmService';
import { confirmOrderDelivery, getOrderFulfilmentSummary } from '../services/orderService';
import { getShipmentCustodyTimeline, getShipments } from '../services/shipmentService';
import { subscribeRealtimeEvents } from '../services/websocketService';

function orderVariant(status) {
  if (['DELIVERED', 'ALLOCATED', 'CONFIRMED'].includes(status)) return 'success';
  if (['BACKORDERED', 'CANCELLED'].includes(status)) return 'danger';
  if (status === 'PARTIALLY_ALLOCATED') return 'warning';
  return 'info';
}

export default function CustomerPortal() {
  const [products, setProducts] = useState([]);
  const [orders, setOrders] = useState([]);
  const [shipments, setShipments] = useState([]);
  const [trackedShipment, setTrackedShipment] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [cart, setCart] = useState([]); // [{ product, quantity }]
  const [deliveryCity, setDeliveryCity] = useState('Mangaluru');
  const [deliveryAddress, setDeliveryAddress] = useState('Mangaluru, Karnataka');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [banner, setBanner] = useState('');
  const [trackingOrderId, setTrackingOrderId] = useState(null);
  const [selectedSummary, setSelectedSummary] = useState(null);
  const [custodyEvents, setCustodyEvents] = useState([]);
  const [loadingSummary, setLoadingSummary] = useState(false);
  const [confirmForm, setConfirmForm] = useState({
    shipment_id: '',
    confirmation_status: 'CONFIRMED_OK',
    reported_good_qty: '',
    reported_damaged_qty: '0',
    reported_missing_qty: '0',
    notes: '',
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [prodRes, ordRes, notifRes, shipRes] = await Promise.all([
        api.get('/products'),
        api.get('/orders/my-orders'),
        listNotifications({ limit: 8 }),
        getShipments().catch(() => ({ data: [] })),
      ]);
      setProducts(prodRes.data || []);
      setOrders(ordRes.data || []);
      setNotifications(notifRes.items || []);
      const shipList = shipRes.data || [];
      setShipments(shipList);
      if (shipList.length > 0 && !trackedShipment) {
        setTrackedShipment(shipList[0]);
      }
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load customer workspace.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
    return subscribeRealtimeEvents((ev) => {
      if (ev.event === 'notification' || ev.event === 'resync' || ev.event === 'shipment:updated') {
        loadAll();
      }
    });
  }, [loadAll]);

  const addToCart = (product) => {
    setCart((prev) => {
      const idx = prev.findIndex((c) => c.product.id === product.id);
      if (idx >= 0) {
        return prev.map((c, i) => (i === idx ? { ...c, quantity: c.quantity + 1 } : c));
      }
      return [...prev, { product, quantity: 1 }];
    });
  };

  const updateQty = (productId, qty) => {
    const val = Math.max(1, Number(qty) || 1);
    setCart((prev) => prev.map((c) => (c.product.id === productId ? { ...c, quantity: val } : c)));
  };

  const removeFromCart = (productId) => {
    setCart((prev) => prev.filter((c) => c.product.id !== productId));
  };

  const handlePlaceOrder = async (e) => {
    e.preventDefault();
    if (cart.length === 0 || submitting) return;
    setSubmitting(true);
    setError('');
    setBanner('');
    try {
      const cityObj = KARNATAKA_CITIES.find((c) => c.name === deliveryCity);
      const res = await api.post('/orders', {
        idempotency_key: `cust-ord-${Date.now()}`,
        items: cart.map((c) => ({ product_id: c.product.id, quantity: c.quantity })),
        delivery_address: deliveryAddress.trim() || cityObj?.label || deliveryCity,
        delivery_lat: cityObj?.lat ?? null,
        delivery_lng: cityObj?.lng ?? null,
        delivery_location_source: cityObj ? 'CUSTOMER_SELECTED_HUB' : 'CUSTOMER_ENTERED',
      });
      setBanner(
        `Order ${res.data.order_number} submitted (${res.data.status} — Allocated: ${res.data.total_allocated_qty}/${res.data.total_ordered_qty}).`
      );
      setCart([]);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to place order.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelOrder = async (orderId, orderNumber) => {
    if (!window.confirm(`Cancel order ${orderNumber}?`)) return;
    setError('');
    setBanner('');
    try {
      await api.post(`/orders/${orderId}/cancel`, { reason: 'Cancelled by customer' });
      setBanner(`Order ${orderNumber} cancelled.`);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Unable to cancel this order.');
    }
  };

  const filteredProducts = products.filter(
    (p) =>
      !search.trim() ||
      p.name.toLowerCase().includes(search.toLowerCase()) ||
      p.sku.toLowerCase().includes(search.toLowerCase())
  );

  const filteredOrders = orders.filter(
    (o) => statusFilter === 'ALL' || o.status === statusFilter
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-white">
            <Package className="h-6 w-6 text-blue-400" />
            Customer Portal
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Browse available products, place orders, track fulfilment timelines, and view your notifications.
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

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Product Browsing */}
        <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-[#0b1329] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <ShoppingBag className="h-5 w-5 text-blue-400" />
              Product Catalogue
            </h2>
            <input
              type="text"
              placeholder="Search products or SKU..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
          </div>
          {filteredProducts.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-400">No products available.</p>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              {filteredProducts.slice(0, 12).map((p) => (
                <div
                  key={p.id}
                  className="flex items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/60 p-3 text-xs"
                >
                  <div>
                    <p className="font-semibold text-white">{p.name}</p>
                    <p className="text-slate-400">
                      SKU: {p.sku} · ${Number(p.unit_cost || 0).toFixed(2)}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => addToCart(p)}
                    className="rounded-lg bg-blue-600/25 px-3 py-1.5 font-medium text-blue-300 hover:bg-blue-600/40"
                  >
                    Add
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Cart & Checkout */}
        <form
          onSubmit={handlePlaceOrder}
          className="rounded-xl border border-slate-800 bg-[#0b1329] p-5 space-y-4"
        >
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <ShoppingCart className="h-5 w-5 text-emerald-400" />
            Order Cart ({cart.length})
          </h2>
          {cart.length === 0 ? (
            <p className="text-xs text-slate-400">Add products from the catalogue to place an order.</p>
          ) : (
            <div className="space-y-2.5 text-xs">
              {cart.map((c) => (
                <div
                  key={c.product.id}
                  className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900/70 p-2.5"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-white">{c.product.name}</p>
                    <p className="text-slate-400">${Number(c.product.unit_cost || 0).toFixed(2)} each</p>
                  </div>
                  <input
                    type="number"
                    min="1"
                    value={c.quantity}
                    onChange={(e) => updateQty(c.product.id, e.target.value)}
                    className="w-16 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-white"
                  />
                  <button
                    type="button"
                    onClick={() => removeFromCart(c.product.id)}
                    aria-label="Remove item"
                    className="text-rose-400 hover:text-rose-300"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
          <div className="space-y-2 border-t border-slate-800 pt-3 text-xs">
            <label className="block font-medium text-slate-300">Delivery Hub / City</label>
            <select
              value={deliveryCity}
              onChange={(e) => {
                const name = e.target.value;
                setDeliveryCity(name);
                const c = KARNATAKA_CITIES.find((x) => x.name === name);
                if (c) setDeliveryAddress(c.label);
              }}
              className="w-full rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
            >
              {KARNATAKA_CITIES.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.label}
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Delivery street / landmark"
              value={deliveryAddress}
              onChange={(e) => setDeliveryAddress(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
            />
          </div>
          <button
            type="submit"
            disabled={cart.length === 0 || submitting}
            className="w-full rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
          >
            {submitting ? 'Submitting Order...' : 'Place Order'}
          </button>
        </form>
      </div>

      {/* My Orders & Fulfilment Timeline */}
      <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Truck className="h-5 w-5 text-blue-400" />
            My Orders & Fulfilment Status
          </h2>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
          >
            <option value="ALL">All Orders</option>
            <option value="ALLOCATED">ALLOCATED</option>
            <option value="PARTIALLY_ALLOCATED">PARTIALLY_ALLOCATED</option>
            <option value="BACKORDERED">BACKORDERED</option>
            <option value="DISPATCHED">DISPATCHED</option>
            <option value="DELIVERED">DELIVERED</option>
            <option value="CANCELLED">CANCELLED</option>
          </select>
        </div>

        {filteredOrders.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-400">No orders placed yet.</p>
        ) : (
          <div className="space-y-3">
            {filteredOrders.map((o) => {
              const isTracking = trackingOrderId === o.id;
              const canTrack = !['CANCELLED'].includes(o.status);
              return (
                <div
                  key={o.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4 text-xs"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-white">{o.order_number}</span>
                      <StatusBadge variant={orderVariant(o.status)}>{o.status}</StatusBadge>
                    </div>
                    <p className="text-slate-400">
                      Ordered: {o.total_ordered_qty} · Allocated: {o.total_allocated_qty} · Shortage:{' '}
                      {o.total_shortage_qty}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {canTrack && (
                      <button
                        type="button"
                        onClick={() => {
                          setTrackingOrderId((prev) => (prev === o.id ? null : o.id));
                          document
                            .getElementById('customer-live-navigation')
                            ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                        }}
                        className={`inline-flex items-center gap-1 rounded border px-3 py-1.5 ${
                          isTracking
                            ? 'border-cyan-500/50 bg-cyan-950/40 text-cyan-200'
                            : 'border-slate-600 text-slate-200 hover:bg-slate-800'
                        }`}
                      >
                        <Navigation className="h-3.5 w-3.5" />
                        {isTracking ? 'Tracking' : 'Track Live'}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={async () => {
                        setLoadingSummary(true);
                        setError('');
                        try {
                          const summary = await getOrderFulfilmentSummary(o.id);
                          setSelectedSummary(summary);
                          setConfirmForm({
                            shipment_id: summary.shipments?.[0]?.id ? String(summary.shipments[0].id) : '',
                            confirmation_status: 'CONFIRMED_OK',
                            reported_good_qty: String(summary.delivered_good_qty || summary.ordered_qty || 0),
                            reported_damaged_qty: '0',
                            reported_missing_qty: '0',
                            notes: '',
                          });
                          if (summary.shipments?.length > 0) {
                            const timeline = await getShipmentCustodyTimeline(summary.shipments[0].tracking_id).catch(() => []);
                            setCustodyEvents(timeline);
                          } else {
                            setCustodyEvents([]);
                          }
                        } catch (err) {
                          setError(err?.response?.data?.detail || 'Failed to load order fulfilment summary.');
                        } finally {
                          setLoadingSummary(false);
                        }
                      }}
                      className="inline-flex items-center gap-1 rounded border border-blue-500/40 px-3 py-1.5 text-blue-200 hover:bg-blue-950/40"
                    >
                      <Package className="h-3.5 w-3.5" />
                      Fulfilment &amp; Custody
                    </button>
                    {['PENDING', 'CONFIRMED', 'ALLOCATED', 'PARTIALLY_ALLOCATED', 'BACKORDERED'].includes(
                      o.status
                    ) && (
                      <button
                        type="button"
                        onClick={() => handleCancelOrder(o.id, o.order_number)}
                        className="inline-flex items-center gap-1 rounded border border-rose-500/40 px-3 py-1.5 text-rose-300 hover:bg-rose-950/40"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Cancel Order
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Stage 6: Order Fulfilment Summary, ETA Transparency, Chain-of-Custody & Delivery Confirmation */}
      {(loadingSummary || selectedSummary) && (
        <div className="rounded-xl border border-blue-500/30 bg-[#0b1329] p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Truck className="h-5 w-5 text-blue-400" />
              Order Fulfilment &amp; Chain-of-Custody
              {selectedSummary ? ` — ${selectedSummary.order_number}` : ''}
            </h2>
            {selectedSummary && (
              <button
                type="button"
                onClick={() => {
                  setSelectedSummary(null);
                  setCustodyEvents([]);
                }}
                className="text-xs text-slate-400 hover:text-white"
              >
                Close
              </button>
            )}
          </div>

          {loadingSummary ? (
            <p className="text-xs text-slate-400">Loading fulfilment summary...</p>
          ) : selectedSummary && (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
                <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                  <p className="text-slate-400">Ordered / Allocated</p>
                  <p className="mt-1 text-sm font-semibold text-white">
                    {selectedSummary.ordered_qty} / {selectedSummary.allocated_qty}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                  <p className="text-slate-400">Delivered Good</p>
                  <p className="mt-1 text-sm font-semibold text-emerald-300">
                    {selectedSummary.delivered_good_qty}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                  <p className="text-slate-400">Damaged / Missing</p>
                  <p className="mt-1 text-sm font-semibold text-amber-300">
                    {selectedSummary.damaged_qty} / {selectedSummary.missing_qty}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                  <p className="text-slate-400">Original vs Revised ETA</p>
                  <p className="mt-1 text-xs text-white">
                    Orig:{' '}
                    {selectedSummary.eta_transparency?.original_eta
                      ? new Date(selectedSummary.eta_transparency.original_eta).toLocaleDateString()
                      : 'Pending'}
                    <br />
                    Rev:{' '}
                    {selectedSummary.eta_transparency?.updated_eta
                      ? new Date(selectedSummary.eta_transparency.updated_eta).toLocaleDateString()
                      : 'Unchanged'}
                  </p>
                  {selectedSummary.eta_transparency?.eta_revision_reason && (
                    <p className="mt-1 text-[11px] text-amber-300">
                      Reason: {selectedSummary.eta_transparency.eta_revision_reason}
                    </p>
                  )}
                </div>
              </div>

              {selectedSummary.shipments?.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Associated Shipments ({selectedSummary.shipments.length})
                  </h3>
                  <div className="space-y-2 text-xs">
                    {selectedSummary.shipments.map((s) => (
                      <div
                        key={s.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/50 p-3"
                      >
                        <div>
                          <span className="font-mono font-semibold text-white">{s.tracking_id}</span>
                          {s.is_replacement && (
                            <span className="ml-2 rounded bg-purple-950/60 px-1.5 py-0.5 text-[10px] text-purple-300 border border-purple-500/30">
                              Replacement
                            </span>
                          )}
                          <p className="text-slate-400">
                            {s.origin} → {s.destination} · Qty: {s.quantity} · Status: {s.status}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={async () => {
                            const timeline = await getShipmentCustodyTimeline(s.tracking_id).catch(() => []);
                            setCustodyEvents(timeline);
                          }}
                          className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 hover:bg-slate-800"
                        >
                          View Custody Timeline
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {custodyEvents.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Customer-Safe Chain-of-Custody Timeline
                  </h3>
                  <div className="space-y-1.5 text-xs">
                    {custodyEvents.map((ev) => (
                      <div
                        key={ev.id}
                        className="flex items-center justify-between gap-2 rounded border border-slate-800/80 bg-slate-950/60 px-3 py-2"
                      >
                        <div>
                          <span className="font-semibold text-cyan-300">{ev.event_type || ev.new_status}</span>
                          <span className="text-slate-400"> · {ev.location}</span>
                          {ev.verification_status && (
                            <span className="ml-2 text-[11px] text-emerald-300">[{ev.verification_status}]</span>
                          )}
                        </div>
                        <span className="text-[11px] text-slate-500">
                          {new Date(ev.timestamp).toLocaleString()}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {selectedSummary.order_status !== 'CANCELLED' && (
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    setError('');
                    setBanner('');
                    try {
                      const res = await confirmOrderDelivery(selectedSummary.order_id, {
                        shipment_id: confirmForm.shipment_id ? Number(confirmForm.shipment_id) : null,
                        confirmation_status: confirmForm.confirmation_status,
                        reported_good_qty: Number(confirmForm.reported_good_qty || 0),
                        reported_damaged_qty: Number(confirmForm.reported_damaged_qty || 0),
                        reported_missing_qty: Number(confirmForm.reported_missing_qty || 0),
                        notes: confirmForm.notes.trim() || null,
                      });
                      setBanner(
                        res.discrepancy_flagged
                          ? 'Delivery discrepancy recorded and operations team alerted for verification.'
                          : 'Delivery confirmation recorded.'
                      );
                      const refreshed = await getOrderFulfilmentSummary(selectedSummary.order_id);
                      setSelectedSummary(refreshed);
                    } catch (err) {
                      setError(err?.response?.data?.detail || 'Failed to submit delivery confirmation.');
                    }
                  }}
                  className="rounded-lg border border-slate-800 bg-slate-900/40 p-4 space-y-3 text-xs"
                >
                  <h3 className="font-semibold text-white">Confirm Receipt or Report Delivery Discrepancy</h3>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                    <div>
                      <label className="block text-slate-400 mb-1">Status</label>
                      <select
                        value={confirmForm.confirmation_status}
                        onChange={(e) => setConfirmForm({ ...confirmForm, confirmation_status: e.target.value })}
                        className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                      >
                        <option value="CONFIRMED_OK">Confirmed OK</option>
                        <option value="QUANTITY_DISCREPANCY">Quantity Discrepancy</option>
                        <option value="DAMAGED_GOODS">Damaged Goods</option>
                        <option value="INCOMPLETE_DELIVERY">Incomplete Delivery</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-slate-400 mb-1">Good Qty</label>
                      <input
                        type="number"
                        min="0"
                        value={confirmForm.reported_good_qty}
                        onChange={(e) => setConfirmForm({ ...confirmForm, reported_good_qty: e.target.value })}
                        className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                      />
                    </div>
                    <div>
                      <label className="block text-slate-400 mb-1">Damaged Qty</label>
                      <input
                        type="number"
                        min="0"
                        value={confirmForm.reported_damaged_qty}
                        onChange={(e) => setConfirmForm({ ...confirmForm, reported_damaged_qty: e.target.value })}
                        className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                      />
                    </div>
                    <div>
                      <label className="block text-slate-400 mb-1">Missing Qty</label>
                      <input
                        type="number"
                        min="0"
                        value={confirmForm.reported_missing_qty}
                        onChange={(e) => setConfirmForm({ ...confirmForm, reported_missing_qty: e.target.value })}
                        className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={confirmForm.notes}
                      onChange={(e) => setConfirmForm({ ...confirmForm, notes: e.target.value })}
                      placeholder="Optional delivery notes or discrepancy details"
                      className="flex-1 rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-white"
                    />
                    <button
                      type="submit"
                      className="rounded bg-blue-600 px-4 py-1.5 font-medium text-white hover:bg-blue-500"
                    >
                      Submit Confirmation
                    </button>
                  </div>
                </form>
              )}
            </>
          )}
        </div>
      )}

      {/* Customer delivery location + live navigation demo (role: customer) */}
      <div
        id="customer-live-navigation"
        className="rounded-xl border border-slate-800 bg-[#0b1329] p-5 space-y-3"
      >
        <h2 className="flex items-center gap-2 text-base font-semibold text-white">
          <Navigation className="h-5 w-5 text-cyan-400" />
          Delivery Location & Live Navigation
        </h2>
        <p className="text-xs text-slate-400">
          Set your delivery city (e.g. Mangaluru). Products depart from the operator warehouse
          (Bengaluru) along the existing OSRM road routes. Press Demo to simulate Truck Loaded →
          Resting → Reached in real time.
        </p>
        <LiveNavigationDemo
          mode="customer"
          orderNumber={
            filteredOrders.find((o) => o.id === trackingOrderId)?.order_number || undefined
          }
        />
      </div>

      {/* Own Shipments & Live Tracking */}
      {shipments.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-white">
              My Shipment Tracking ({shipments.length})
            </h2>
            <select
              value={trackedShipment?.id || ''}
              onChange={(e) => {
                const found = shipments.find((s) => s.id === e.target.value);
                if (found) setTrackedShipment(found);
              }}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            >
              {shipments.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.id} {s.is_replacement ? '(Replacement Fulfilment)' : ''} — {s.status}
                </option>
              ))}
            </select>
          </div>
          {trackedShipment && (
            <LiveTrackingPanel
              shipment={trackedShipment}
              canShareGps={false}
              onShipmentUpdated={loadAll}
            />
          )}
        </div>
      )}

      {/* Recent Customer Notifications */}
      <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-5 space-y-3">
        <h2 className="flex items-center gap-2 text-base font-semibold text-white">
          <Bell className="h-5 w-5 text-blue-400" />
          Recent Order & Delivery Notifications
        </h2>
        {notifications.length === 0 ? (
          <p className="text-xs text-slate-400">No notifications yet.</p>
        ) : (
          <div className="space-y-2 text-xs">
            {notifications.map((n) => (
              <div
                key={n.id}
                className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-900/50 p-3"
              >
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />
                <div>
                  <p className="font-semibold text-white">{n.title}</p>
                  <p className="text-slate-300">{n.message}</p>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
