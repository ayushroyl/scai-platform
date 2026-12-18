import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  PackagePlus,
  RefreshCw,
  Search,
  ShoppingCart,
  Trash2,
  XCircle,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import Header from '../components/Header';
import Loading from '../components/Loading';
import StatusBadge from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import {
  cancelOrder,
  getAllOrders,
  getInventoryAvailability,
  getMyOrders,
  getProductsCatalog,
  placeOrder,
  updateOrderStatus,
} from '../services/orderService';

const STATUS_FILTERS = [
  'All',
  'FULLY_ALLOCATED',
  'PARTIALLY_ALLOCATED',
  'BACKORDERED',
  'CONFIRMED',
  'DISPATCHED',
  'DELIVERED',
  'CANCELLED',
];

export default function CustomerOrders() {
  const { user } = useAuth();
  const isOperator = user?.role === 'admin' || user?.role === 'operator';
  const canPlaceOrder = ['customer', 'operator', 'admin'].includes(user?.role);

  const [products, setProducts] = useState([]);
  const [availability, setAvailability] = useState([]);
  const [orders, setOrders] = useState([]);
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [cart, setCart] = useState([]);
  const [orderNotes, setOrderNotes] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [prodData, availData, orderData] = await Promise.all([
        getProductsCatalog(),
        getInventoryAvailability(),
        isOperator
          ? getAllOrders({
              status: statusFilter === 'All' ? undefined : statusFilter,
            })
          : getMyOrders(),
      ]);
      setProducts(Array.isArray(prodData) ? prodData : []);
      setAvailability(Array.isArray(availData) ? availData : []);
      setOrders(Array.isArray(orderData) ? orderData : []);
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load orders data');
    } finally {
      setLoading(false);
    }
  }, [isOperator, statusFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const filteredOrders = useMemo(() => {
    return orders.filter((o) => {
      const matchStatus = statusFilter === 'All' || o.status === statusFilter;
      const matchSearch =
        !search ||
        o.order_number.toLowerCase().includes(search.toLowerCase()) ||
        (o.customer_ref || '').toLowerCase().includes(search.toLowerCase());
      return matchStatus && matchSearch;
    });
  }, [orders, search, statusFilter]);

  const addToCart = (product) => {
    setError('');
    setSuccessMsg('');
    setCart((prev) => {
      const existing = prev.find((item) => item.product_id === product.id);
      if (existing) {
        return prev.map((item) =>
          item.product_id === product.id
            ? { ...item, quantity: item.quantity + 1 }
            : item
        );
      }
      return [
        ...prev,
        {
          product_id: product.id,
          sku: product.sku,
          name: product.name,
          unit_cost: Number(product.unit_cost || 0),
          available_stock: product.available_stock,
          quantity: 1,
        },
      ];
    });
  };

  const updateCartQty = (productId, qty) => {
    const parsed = Math.max(1, Number(qty) || 1);
    setCart((prev) =>
      prev.map((item) =>
        item.product_id === productId ? { ...item, quantity: parsed } : item
      )
    );
  };

  const removeFromCart = (productId) => {
    setCart((prev) => prev.filter((item) => item.product_id !== productId));
  };

  const handlePlaceOrder = async (e) => {
    e.preventDefault();
    if (cart.length === 0) {
      setError('Add at least one product before submitting an order.');
      return;
    }
    setSubmitting(true);
    setError('');
    setSuccessMsg('');
    try {
      const idempotencyKey = `${user?.username || 'USR'}-${Date.now()}`.slice(0, 48);
      const created = await placeOrder({
        items: cart.map((c) => ({ product_id: c.product_id, quantity: c.quantity })),
        idempotency_key: idempotencyKey,
        notes: orderNotes || undefined,
      });
      setCart([]);
      setOrderNotes('');
      setSelectedOrder(created);
      setSuccessMsg(
        `Order ${created.order_number} submitted (${created.status}): ${created.total_allocated_qty}/${created.total_ordered_qty} units allocated.`
      );
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Order submission failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelOrder = async (order) => {
    const confirmed = window.confirm(
      `Cancel order ${order.order_number} and release all reserved inventory?`
    );
    if (!confirmed) return;
    setError('');
    setSuccessMsg('');
    try {
      const updated = await cancelOrder(order.id, 'Cancelled from SCAI Order Portal');
      setSelectedOrder(updated);
      setSuccessMsg(`Order ${updated.order_number} cancelled and reserved stock released.`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Cancellation failed');
    }
  };

  const handleStatusChange = async (orderId, nextStatus) => {
    setError('');
    setSuccessMsg('');
    try {
      const updated = await updateOrderStatus(orderId, nextStatus);
      setSelectedOrder(updated);
      setSuccessMsg(`Order ${updated.order_number} updated to ${updated.status}.`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Status update failed');
    }
  };

  if (loading && orders.length === 0 && products.length === 0) {
    return (
      <div className="min-h-screen bg-[#060b16] text-slate-100">
        <Header title="Customer Orders & Inventory Allocation" />
        <Loading message="Loading operational catalog and orders..." />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#060b16] text-slate-100">
      <Header
        title={isOperator ? 'Order Management & Allocation' : 'Product Catalog & My Orders'}
        subtitle="Real-time operational stock checks, multi-warehouse allocation, shortages & reservation control"
      />

      <main className="mx-auto max-w-7xl space-y-6 p-6">
        {error && (
          <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
        )}
        {successMsg && (
          <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
            <span>{successMsg}</span>
          </div>
        )}

        {/* Product Catalog + Order Builder */}
        {canPlaceOrder && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 lg:col-span-2">
              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Boxes className="h-5 w-5 text-blue-400" />
                  <h2 className="text-base font-semibold text-white">
                    Operational Product Catalog
                  </h2>
                </div>
                <button
                  type="button"
                  onClick={loadData}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Refresh
                </button>
              </div>

              {products.length === 0 ? (
                <p className="py-6 text-center text-sm text-slate-400">
                  No products found in operational catalog.
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {products.map((p) => (
                    <div
                      key={p.id}
                      className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#0f1a31] p-3.5"
                    >
                      <div>
                        <p className="text-xs font-mono text-blue-400">{p.sku}</p>
                        <p className="font-medium text-white">{p.name}</p>
                        <p className="mt-1 text-xs text-slate-400">
                          Available:{' '}
                          <span
                            className={
                              p.available_stock > 0
                                ? 'font-semibold text-emerald-400'
                                : 'font-semibold text-rose-400'
                            }
                          >
                            {p.available_stock}
                          </span>{' '}
                          {p.unit} · ${p.unit_cost}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => addToCart(p)}
                        className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-500"
                      >
                        <PackagePlus className="h-3.5 w-3.5" />
                        Add
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Cart / Order Submission */}
            <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
              <div className="mb-4 flex items-center gap-2">
                <ShoppingCart className="h-5 w-5 text-indigo-400" />
                <h2 className="text-base font-semibold text-white">New Order</h2>
              </div>

              <form onSubmit={handlePlaceOrder} className="space-y-4">
                {cart.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-slate-700 p-4 text-center text-xs text-slate-400">
                    Select products from the catalog to build an order.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {cart.map((item) => (
                      <div
                        key={item.product_id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#0f1a31] p-2.5 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <p className="truncate font-medium text-white">{item.name}</p>
                          <p className="text-slate-400">Avail: {item.available_stock}</p>
                        </div>
                        <input
                          type="number"
                          min={1}
                          value={item.quantity}
                          onChange={(e) => updateCartQty(item.product_id, e.target.value)}
                          className="w-16 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-right text-white"
                        />
                        <button
                          type="button"
                          onClick={() => removeFromCart(item.product_id)}
                          className="text-slate-400 hover:text-rose-400"
                          aria-label="Remove item"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <div>
                  <label className="mb-1 block text-xs text-slate-400">
                    Order Notes (optional)
                  </label>
                  <input
                    type="text"
                    value={orderNotes}
                    onChange={(e) => setOrderNotes(e.target.value)}
                    placeholder="Delivery instructions..."
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white placeholder-slate-500"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting || cart.length === 0}
                  className="w-full rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {submitting ? 'Allocating Inventory...' : 'Submit Order'}
                </button>
              </form>
            </section>
          </div>
        )}

        {/* Orders List + Details */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 lg:col-span-2">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-white">
                {isOperator ? 'All Customer Orders' : 'My Orders'}
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
                  <input
                    type="text"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search order #..."
                    className="rounded-lg border border-slate-700 bg-slate-900 py-1.5 pl-8 pr-3 text-xs text-white"
                  />
                </div>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                >
                  {STATUS_FILTERS.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {filteredOrders.length === 0 ? (
              <p className="py-8 text-center text-sm text-slate-400">
                No matching orders found.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-2 pr-3">Order #</th>
                      <th className="py-2 pr-3">Customer</th>
                      <th className="py-2 pr-3">Allocated / Ordered</th>
                      <th className="py-2 pr-3">Shortage</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {filteredOrders.map((ord) => (
                      <tr
                        key={ord.id}
                        onClick={() => setSelectedOrder(ord)}
                        className={`cursor-pointer hover:bg-slate-800/40 ${
                          selectedOrder?.id === ord.id ? 'bg-blue-950/30' : ''
                        }`}
                      >
                        <td className="py-2.5 pr-3 font-mono text-blue-300">
                          {ord.order_number}
                        </td>
                        <td className="py-2.5 pr-3 text-slate-300">{ord.customer_ref}</td>
                        <td className="py-2.5 pr-3 text-white">
                          {ord.total_allocated_qty} / {ord.total_ordered_qty}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={
                              ord.total_shortage_qty > 0
                                ? 'font-semibold text-amber-400'
                                : 'text-slate-400'
                            }
                          >
                            {ord.total_shortage_qty}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3">
                          <StatusBadge status={ord.status} />
                        </td>
                        <td
                          className="py-2.5 text-right"
                          onClick={(e) => e.stopPropagation()}
                        >
                          {['PENDING', 'CONFIRMED', 'PARTIALLY_ALLOCATED', 'FULLY_ALLOCATED', 'BACKORDERED'].includes(
                            ord.status
                          ) && (
                            <button
                              type="button"
                              onClick={() => handleCancelOrder(ord)}
                              className="inline-flex items-center gap-1 rounded border border-rose-500/40 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-950/60"
                            >
                              <XCircle className="h-3 w-3" />
                              Cancel
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Selected Order Allocation Details */}
          <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
            <h2 className="mb-3 text-base font-semibold text-white">
              Allocation & Shortage Detail
            </h2>
            {!selectedOrder ? (
              <p className="text-xs text-slate-400">
                Click any order row to inspect warehouse allocations, reservations, and shortages.
              </p>
            ) : (
              <div className="space-y-4 text-xs">
                <div className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3">
                  <p className="font-mono text-sm text-blue-300">
                    {selectedOrder.order_number}
                  </p>
                  <p className="mt-1 text-slate-300">
                    Status: <span className="font-semibold text-white">{selectedOrder.status}</span>
                  </p>
                  <p className="text-slate-400">Total: ${selectedOrder.total_amount}</p>
                  {isOperator &&
                    ['FULLY_ALLOCATED', 'PARTIALLY_ALLOCATED', 'CONFIRMED', 'DISPATCHED'].includes(
                      selectedOrder.status
                    ) && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {['FULLY_ALLOCATED', 'PARTIALLY_ALLOCATED'].includes(
                          selectedOrder.status
                        ) && (
                          <button
                            type="button"
                            onClick={() => handleStatusChange(selectedOrder.id, 'CONFIRMED')}
                            className="rounded bg-blue-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-blue-500"
                          >
                            Confirm
                          </button>
                        )}
                        {['FULLY_ALLOCATED', 'PARTIALLY_ALLOCATED', 'CONFIRMED'].includes(
                          selectedOrder.status
                        ) && (
                          <button
                            type="button"
                            onClick={() => handleStatusChange(selectedOrder.id, 'DISPATCHED')}
                            className="rounded bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-500"
                          >
                            Dispatch
                          </button>
                        )}
                        {selectedOrder.status === 'DISPATCHED' && (
                          <button
                            type="button"
                            onClick={() => handleStatusChange(selectedOrder.id, 'DELIVERED')}
                            className="rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-500"
                          >
                            Mark Delivered
                          </button>
                        )}
                      </div>
                    )}
                </div>

                <div className="space-y-2.5">
                  {selectedOrder.items?.map((item) => (
                    <div
                      key={item.id}
                      className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3"
                    >
                      <p className="font-semibold text-white">
                        {item.product_name || item.sku}
                      </p>
                      <p className="mt-1 text-slate-300">
                        Ordered: {item.ordered_qty} · Allocated:{' '}
                        <span className="text-emerald-400">{item.allocated_qty}</span> ·
                        Shortage:{' '}
                        <span className="text-amber-400">{item.shortage_qty}</span>
                      </p>
                      {item.allocations?.length > 0 && (
                        <ul className="mt-2 space-y-1 border-t border-slate-800 pt-2 text-[11px] text-slate-400">
                          {item.allocations.map((alloc) => (
                            <li key={alloc.reservation_id}>
                              {alloc.warehouse_name || `WH-${alloc.warehouse_id}`}:{' '}
                              {alloc.reserved_qty} units ({alloc.status})
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        </div>

        {/* Operator Live Warehouse Availability Table */}
        {isOperator && availability.length > 0 && (
          <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
            <h2 className="mb-3 text-base font-semibold text-white">
              Live Warehouse Availability Breakdown
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-3">SKU</th>
                    <th className="py-2 pr-3">Warehouse</th>
                    <th className="py-2 pr-3">On-Hand</th>
                    <th className="py-2 pr-3">Reserved</th>
                    <th className="py-2 pr-3">Damaged</th>
                    <th className="py-2 pr-3">Incoming (Excluded)</th>
                    <th className="py-2">Available</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {availability.map((row) => (
                    <tr key={row.inventory_id}>
                      <td className="py-2 pr-3 font-mono text-blue-300">{row.sku}</td>
                      <td className="py-2 pr-3 text-slate-300">{row.warehouse_name}</td>
                      <td className="py-2 pr-3">{row.on_hand_qty}</td>
                      <td className="py-2 pr-3 text-amber-300">{row.reserved_qty}</td>
                      <td className="py-2 pr-3 text-rose-300">{row.damaged_qty}</td>
                      <td className="py-2 pr-3 text-slate-400">{row.incoming_qty}</td>
                      <td className="py-2 font-semibold text-emerald-400">
                        {row.available_stock}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
