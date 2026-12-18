import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  PackageCheck,
  Play,
  RefreshCw,
  TrendingUp,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import Header from '../components/Header';
import Loading from '../components/Loading';
import StatusBadge from '../components/StatusBadge';
import {
  approveReplenishmentRecommendation,
  generateReplenishmentRecommendation,
  getPurchaseOrders,
  getReplenishmentAnalysis,
  getReplenishmentOverview,
  getReplenishmentRecommendations,
  receivePurchaseOrder,
  rejectReplenishmentRecommendation,
  runReplenishmentMonitor,
} from '../services/replenishmentService';

export default function ReplenishmentDashboard() {
  const [overview, setOverview] = useState(null);
  const [analyses, setAnalyses] = useState([]);
  const [recommendations, setRecommendations] = useState([]);
  const [purchaseOrders, setPurchaseOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [ov, an, recs, pos] = await Promise.all([
        getReplenishmentOverview(),
        getReplenishmentAnalysis(),
        getReplenishmentRecommendations(),
        getPurchaseOrders(),
      ]);
      setOverview(ov);
      setAnalyses(Array.isArray(an) ? an : []);
      setRecommendations(Array.isArray(recs) ? recs : []);
      setPurchaseOrders(Array.isArray(pos) ? pos : []);
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load replenishment data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleRunMonitor = async () => {
    setError('');
    setSuccessMsg('');
    try {
      const res = await runReplenishmentMonitor();
      setSuccessMsg(
        `Monitoring scan complete: evaluated ${res.evaluated_count} SKUs, ${res.alerts_count} below ROP.`
      );
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Monitoring scan failed');
    }
  };

  const handleGenerate = async (item) => {
    setError('');
    setSuccessMsg('');
    try {
      const rec = await generateReplenishmentRecommendation({
        product_id: item.product_id,
        warehouse_id: item.warehouse_id,
      });
      setSuccessMsg(`Generated recommendation ${rec.recommendation_code} (${rec.recommended_qty}u).`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to generate recommendation');
    }
  };

  const handleApprove = async (rec) => {
    if (!window.confirm(`Approve ${rec.recommendation_code} and create Purchase Order for ${rec.recommended_qty} units?`)) {
      return;
    }
    setError('');
    setSuccessMsg('');
    try {
      const res = await approveReplenishmentRecommendation(rec.id);
      setSuccessMsg(`Approved ${rec.recommendation_code}; created PO ${res.purchase_order.po_number}.`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Approval failed');
    }
  };

  const handleReject = async (rec) => {
    setError('');
    setSuccessMsg('');
    try {
      await rejectReplenishmentRecommendation(rec.id, 'Rejected by operator');
      setSuccessMsg(`Rejected ${rec.recommendation_code}.`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Rejection failed');
    }
  };

  const handleReceivePO = async (po) => {
    const qtyStr = window.prompt(`Enter good received quantity for ${po.po_number} (remaining: ${po.remaining_qty}):`, String(po.remaining_qty));
    if (!qtyStr) return;
    const qty = Number(qtyStr);
    if (!Number.isFinite(qty) || qty <= 0) {
      setError('Please enter a valid positive quantity.');
      return;
    }
    setError('');
    setSuccessMsg('');
    try {
      const res = await receivePurchaseOrder(po.id, {
        received_qty: qty,
        damaged_qty: 0,
        idempotency_key: `PO-${po.id}-${Date.now()}`,
        notes: 'Verified warehouse receipt',
      });
      setSuccessMsg(`Recorded receipt ${res.receipt.receipt_code} for ${po.po_number}.`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Receipt recording failed');
    }
  };

  if (loading && !overview) {
    return (
      <div className="min-h-screen bg-[#060b16] text-slate-100">
        <Header title="Intelligent Inventory Replenishment" />
        <Loading message="Loading demand forecasts, safety stock & PO projections..." />
      </div>
    );
  }

  const kpis = [
    { label: 'Products Monitored', value: overview?.total_monitored ?? 0 },
    { label: 'Below Reorder Point', value: overview?.below_reorder_point ?? 0 },
    { label: 'Critical Stockouts', value: overview?.critical_stockouts ?? 0 },
    { label: 'Pending Recommendations', value: overview?.pending_recommendations ?? 0 },
    { label: 'Open Purchase Orders', value: overview?.approved_purchase_orders ?? 0 },
    { label: 'Overdue Incoming POs', value: overview?.overdue_purchase_orders ?? 0 },
  ];

  return (
    <div className="min-h-screen bg-[#060b16] text-slate-100">
      <Header
        title="Intelligent Inventory Replenishment"
        subtitle="Forecast-driven ROP, Safety Stock, EOQ, PO lifecycle & verified warehouse receipts"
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

        {/* Overview KPIs + Monitoring Action */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="grid flex-1 grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {kpis.map((k) => (
              <div
                key={k.label}
                className="rounded-xl border border-slate-800 bg-[#0b1324] p-3.5"
              >
                <p className="text-[11px] text-slate-400">{k.label}</p>
                <p className="mt-1 text-xl font-bold text-white">{k.value}</p>
              </div>
            ))}
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleRunMonitor}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
            >
              <Play className="h-3.5 w-3.5" />
              Run Monitoring Scan
            </button>
            <button
              type="button"
              onClick={loadData}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        {/* Product Replenishment Analysis */}
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
          <div className="mb-4 flex items-center gap-2">
            <TrendingUp className="h-5 w-5 text-blue-400" />
            <h2 className="text-base font-semibold text-white">
              Product & Warehouse Replenishment Analysis
            </h2>
          </div>
          {analyses.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-400">
              No operational inventory records found.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-3">SKU / Warehouse</th>
                    <th className="py-2 pr-3">Avail / Incoming</th>
                    <th className="py-2 pr-3">Forecast (Daily)</th>
                    <th className="py-2 pr-3">SS / ROP / EOQ</th>
                    <th className="py-2 pr-3">Suggested Order</th>
                    <th className="py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {analyses.map((a) => (
                    <tr key={`${a.product_id}-${a.warehouse_id}`}>
                      <td className="py-2.5 pr-3">
                        <p className="font-mono text-blue-300">{a.sku}</p>
                        <p className="text-[11px] text-slate-400">{a.warehouse_name}</p>
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className={a.below_rop ? 'font-semibold text-amber-400' : 'text-emerald-400'}>
                          {a.available_qty}
                        </span>{' '}
                        / <span className="text-slate-300">{a.eligible_incoming_qty} in</span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <p className="text-white">{a.forecast_daily_demand}/d</p>
                        <p className="text-[10px] text-slate-400">{a.forecast_source}</p>
                      </td>
                      <td className="py-2.5 pr-3 text-slate-300">
                        SS {a.safety_stock} · ROP {a.reorder_point} ·{' '}
                        {a.eoq_available ? `EOQ ${a.eoq}` : 'EOQ N/A'}
                      </td>
                      <td className="py-2.5 pr-3 font-semibold text-white">
                        {a.recommended_qty} u
                      </td>
                      <td className="py-2.5 text-right">
                        <button
                          type="button"
                          onClick={() => handleGenerate(a)}
                          className="rounded bg-blue-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-blue-500"
                        >
                          Generate Proposal
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Recommendations & Approvals */}
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
          <div className="mb-4 flex items-center gap-2">
            <ClipboardCheck className="h-5 w-5 text-emerald-400" />
            <h2 className="text-base font-semibold text-white">
              Replenishment Recommendations (Human Approval Required)
            </h2>
          </div>
          {recommendations.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-400">
              No replenishment recommendations generated yet.
            </p>
          ) : (
            <div className="space-y-3">
              {recommendations.map((rec) => (
                <div
                  key={rec.id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-800 bg-[#0f1a31] p-4 text-xs"
                >
                  <div className="max-w-3xl space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-blue-300">{rec.recommendation_code}</span>
                      <StatusBadge status={rec.status} />
                      <span className="text-slate-400">
                        {rec.sku} @ {rec.warehouse_name}
                      </span>
                    </div>
                    <p className="text-slate-200">{rec.reason}</p>
                    <p className="text-[11px] text-slate-400">
                      Supplier: {rec.suggested_supplier_ref} · Qty: {rec.recommended_qty} · Est. Cost:{' '}
                      {rec.estimated_cost ? `$${rec.estimated_cost}` : 'N/A'} · Method: {rec.safety_stock_method}
                    </p>
                  </div>
                  {['GENERATED', 'PENDING_REVIEW'].includes(rec.status) && (
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleApprove(rec)}
                        className="rounded bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-500"
                      >
                        Approve & Create PO
                      </button>
                      <button
                        type="button"
                        onClick={() => handleReject(rec)}
                        className="rounded border border-rose-500/40 px-3 py-1.5 text-rose-300 hover:bg-rose-950/60"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Purchase Orders & Verified Receipts */}
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
          <div className="mb-4 flex items-center gap-2">
            <PackageCheck className="h-5 w-5 text-indigo-400" />
            <h2 className="text-base font-semibold text-white">
              Purchase Orders & Verified Receipts
            </h2>
          </div>
          {purchaseOrders.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-400">
              No purchase orders created yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-3">PO #</th>
                    <th className="py-2 pr-3">SKU</th>
                    <th className="py-2 pr-3">Supplier</th>
                    <th className="py-2 pr-3">Received / Ordered</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {purchaseOrders.map((po) => (
                    <tr key={po.id}>
                      <td className="py-2.5 pr-3 font-mono text-blue-300">
                        {po.po_number}{' '}
                        {po.is_overdue && (
                          <span className="ml-1 rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-300">
                            OVERDUE
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 pr-3">{po.sku}</td>
                      <td className="py-2.5 pr-3 text-slate-300">{po.supplier_ref}</td>
                      <td className="py-2.5 pr-3">
                        {po.received_qty} / {po.ordered_qty}
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge status={po.status} />
                      </td>
                      <td className="py-2.5 text-right">
                        {['APPROVED', 'ORDERED', 'PARTIALLY_RECEIVED'].includes(po.status) && (
                          <button
                            type="button"
                            onClick={() => handleReceivePO(po)}
                            className="rounded bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-500"
                          >
                            Record Receipt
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
      </main>
    </div>
  );
}
