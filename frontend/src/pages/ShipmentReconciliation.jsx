import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  PackageCheck,
  PackagePlus,
  RefreshCw,
  RotateCcw,
  Search,
} from 'lucide-react';
import StatusBadge from '../components/StatusBadge';
import {
  createManifest,
  getReconciliationOverview,
  getReconciliationRecord,
  investigateDiscrepancy,
  listManifests,
  listReconciliationRecords,
  recordGoodsReceipt,
  reverseGoodsReceipt,
} from '../services/reconciliationService';

const STATUS_OPTIONS = [
  'ALL',
  'DISPATCHED',
  'PARTIALLY_RECEIVED',
  'FULLY_RECEIVED',
  'DISCREPANCY_DETECTED',
  'UNDER_INVESTIGATION',
  'RESOLVED',
  'CLOSED',
];

const INVESTIGATION_STATUS_CHOICES = [
  'UNDER_INVESTIGATION',
  'RESOLVED',
  'CLOSED',
];

function statusTone(status) {
  if (status === 'FULLY_RECEIVED' || status === 'RESOLVED' || status === 'CLOSED') {
    return 'success';
  }
  if (status === 'DISCREPANCY_DETECTED' || status === 'UNDER_INVESTIGATION') {
    return 'danger';
  }
  if (status === 'PARTIALLY_RECEIVED' || status === 'PARTIAL_RECEIPT_OPEN') {
    return 'warning';
  }
  return 'info';
}

export default function ShipmentReconciliation() {
  const [overview, setOverview] = useState(null);
  const [records, setRecords] = useState([]);
  const [manifests, setManifests] = useState([]);
  const [selectedDetail, setSelectedDetail] = useState(null);

  const [statusFilter, setStatusFilter] = useState('ALL');
  const [discrepancyOnly, setDiscrepancyOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [banner, setBanner] = useState('');

  // Create Manifest Form
  const [manifestForm, setManifestForm] = useState({
    shipment_id: '',
    loaded_qty: '',
    expected_qty: '',
    product_id: '',
    warehouse_id: '',
    dispatch_location: '',
    carrier_ref: '',
    evidence_reference: '',
    allow_excess_override: false,
  });

  // Record Goods Receipt Form
  const [receiptForm, setReceiptForm] = useState({
    manifest_id: '',
    good_received_qty: '',
    damaged_received_qty: '0',
    rejected_qty: '0',
    finalize_reconciliation: false,
    discrepancy_reason: '',
    evidence_reference: '',
    remarks: '',
  });

  // Discrepancy Investigation Form
  const [investigateForm, setInvestigateForm] = useState({
    investigation_status: 'UNDER_INVESTIGATION',
    root_cause: '',
    investigation_notes: '',
    evidence_reference: '',
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = {};
      if (statusFilter !== 'ALL') params.investigation_status = statusFilter;
      if (discrepancyOnly) params.discrepancy_only = true;
      const [ov, recs, mfs] = await Promise.all([
        getReconciliationOverview(),
        listReconciliationRecords(params),
        listManifests(),
      ]);
      setOverview(ov);
      setRecords(recs);
      setManifests(mfs);
      if (recs.length > 0 && !receiptForm.manifest_id) {
        setReceiptForm((prev) => ({
          ...prev,
          manifest_id: String(recs[0].manifest_id),
        }));
      }
    } catch (err) {
      setError(err?.response?.data?.detail || err.message || 'Failed to load reconciliation data.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter, discrepancyOnly, receiptForm.manifest_id]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const selectRecord = async (reconId) => {
    try {
      const detail = await getReconciliationRecord(reconId);
      setSelectedDetail(detail);
      setInvestigateForm({
        investigation_status:
          detail.investigation_status === 'DISCREPANCY_DETECTED'
            ? 'UNDER_INVESTIGATION'
            : detail.investigation_status || 'UNDER_INVESTIGATION',
        root_cause: detail.root_cause || '',
        investigation_notes: detail.investigation_notes || '',
        evidence_reference: detail.evidence_reference || '',
      });
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load reconciliation detail.');
    }
  };

  const handleCreateManifest = async (e) => {
    e.preventDefault();
    setError('');
    setBanner('');
    try {
      const payload = {
        shipment_id: Number(manifestForm.shipment_id),
        loaded_qty: Number(manifestForm.loaded_qty),
        expected_qty: Number(manifestForm.expected_qty || manifestForm.loaded_qty),
        product_id: manifestForm.product_id ? Number(manifestForm.product_id) : null,
        warehouse_id: manifestForm.warehouse_id ? Number(manifestForm.warehouse_id) : null,
        dispatch_location: manifestForm.dispatch_location || null,
        carrier_ref: manifestForm.carrier_ref || null,
        evidence_reference: manifestForm.evidence_reference || null,
        allow_excess_override: manifestForm.allow_excess_override,
        idempotency_key: `mf-${manifestForm.shipment_id}-${Date.now()}`,
      };
      const created = await createManifest(payload);
      setBanner(`Manifest ${created.manifest_number} created (Loaded: ${created.loaded_qty}).`);
      setManifestForm({
        shipment_id: '',
        loaded_qty: '',
        expected_qty: '',
        product_id: '',
        warehouse_id: '',
        dispatch_location: '',
        carrier_ref: '',
        evidence_reference: '',
        allow_excess_override: false,
      });
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to create dispatch manifest.');
    }
  };

  const handleRecordReceipt = async (e) => {
    e.preventDefault();
    setError('');
    setBanner('');
    try {
      const payload = {
        manifest_id: Number(receiptForm.manifest_id),
        good_received_qty: Number(receiptForm.good_received_qty || 0),
        damaged_received_qty: Number(receiptForm.damaged_received_qty || 0),
        rejected_qty: Number(receiptForm.rejected_qty || 0),
        finalize_reconciliation: receiptForm.finalize_reconciliation,
        discrepancy_reason: receiptForm.discrepancy_reason || null,
        evidence_reference: receiptForm.evidence_reference || null,
        remarks: receiptForm.remarks || null,
        idempotency_key: `rcpt-${receiptForm.manifest_id}-${Date.now()}`,
      };
      const res = await recordGoodsReceipt(payload);
      setBanner(
        `Receipt ${res.receipt.receipt_number} recorded. Status: ${res.reconciliation.investigation_status} (Remaining: ${res.reconciliation.remaining_qty}, Missing: ${res.reconciliation.missing_qty}).`
      );
      setReceiptForm((prev) => ({
        ...prev,
        good_received_qty: '',
        damaged_received_qty: '0',
        rejected_qty: '0',
        finalize_reconciliation: false,
        discrepancy_reason: '',
        evidence_reference: '',
        remarks: '',
      }));
      await loadAll();
      if (res.reconciliation?.id) {
        await selectRecord(res.reconciliation.id);
      }
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to record goods receipt.');
    }
  };

  const handleReverseReceipt = async (receiptId) => {
    const reason = window.prompt('Enter audit reason for reversing this receipt checkpoint:');
    if (!reason || reason.trim().length < 3) return;
    setError('');
    setBanner('');
    try {
      const res = await reverseGoodsReceipt(receiptId, reason.trim());
      setBanner(
        `Receipt #${receiptId} reversed via compensating inventory transaction. Updated status: ${res.reconciliation.investigation_status}.`
      );
      await loadAll();
      await selectRecord(res.reconciliation.id);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to reverse receipt.');
    }
  };

  const handleInvestigate = async (e) => {
    e.preventDefault();
    if (!selectedDetail) return;
    setError('');
    setBanner('');
    try {
      const updated = await investigateDiscrepancy(selectedDetail.id, investigateForm);
      setBanner(
        `Reconciliation #${updated.id} updated to ${updated.investigation_status}.`
      );
      await loadAll();
      await selectRecord(updated.id);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to update investigation.');
    }
  };

  const selectedReceiptRecon = records.find(
    (r) => String(r.manifest_id) === String(receiptForm.manifest_id)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-white">
            <ClipboardCheck className="h-6 w-6 text-blue-400" />
            Shipment Reconciliation & Goods Receipt
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Auditable dispatch manifests, partial goods receipts, inventory credit controls, and discrepancy investigations.
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/80 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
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

      {overview && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs font-medium text-slate-400">Manifests</span>
            <p className="mt-1 text-2xl font-bold text-white">{overview.total_manifests}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs font-medium text-slate-400">Loaded Qty</span>
            <p className="mt-1 text-2xl font-bold text-blue-300">{overview.total_loaded_qty}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs font-medium text-slate-400">Good Received</span>
            <p className="mt-1 text-2xl font-bold text-emerald-400">{overview.total_good_received}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs font-medium text-slate-400">Damaged</span>
            <p className="mt-1 text-2xl font-bold text-amber-400">{overview.total_damaged_received}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs font-medium text-slate-400">Missing Qty</span>
            <p className="mt-1 text-2xl font-bold text-rose-400">{overview.total_missing_qty}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-4">
            <span className="text-xs font-medium text-slate-400">Discrepancy Rate</span>
            <p className="mt-1 text-2xl font-bold text-white">{overview.discrepancy_rate_pct}%</p>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Create Dispatch Manifest */}
        <form
          onSubmit={handleCreateManifest}
          className="space-y-4 rounded-xl border border-slate-800 bg-[#0b1329] p-5"
        >
          <div className="flex items-center gap-2 text-base font-semibold text-white">
            <PackagePlus className="h-5 w-5 text-blue-400" />
            Create Dispatch Manifest
          </div>
          <div className="grid grid-cols-2 gap-3">
            <input
              type="number"
              required
              min="1"
              placeholder="Shipment ID *"
              value={manifestForm.shipment_id}
              onChange={(e) => setManifestForm({ ...manifestForm, shipment_id: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="number"
              required
              min="1"
              placeholder="Loaded Qty *"
              value={manifestForm.loaded_qty}
              onChange={(e) => setManifestForm({ ...manifestForm, loaded_qty: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="number"
              min="0"
              placeholder="Expected Qty"
              value={manifestForm.expected_qty}
              onChange={(e) => setManifestForm({ ...manifestForm, expected_qty: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="number"
              min="1"
              placeholder="Product ID"
              value={manifestForm.product_id}
              onChange={(e) => setManifestForm({ ...manifestForm, product_id: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="number"
              min="1"
              placeholder="Warehouse ID"
              value={manifestForm.warehouse_id}
              onChange={(e) => setManifestForm({ ...manifestForm, warehouse_id: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="text"
              placeholder="Carrier Ref / Vehicle"
              value={manifestForm.carrier_ref}
              onChange={(e) => setManifestForm({ ...manifestForm, carrier_ref: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
          </div>
          <input
            type="text"
            placeholder="Dispatch Location / Evidence Ref"
            value={manifestForm.evidence_reference}
            onChange={(e) =>
              setManifestForm({ ...manifestForm, evidence_reference: e.target.value })
            }
            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
          />
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={manifestForm.allow_excess_override}
              onChange={(e) =>
                setManifestForm({ ...manifestForm, allow_excess_override: e.target.checked })
              }
            />
            Allow excess override above authorized order quantity
          </label>
          <button
            type="submit"
            className="w-full rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500"
          >
            Finalize Dispatch Manifest
          </button>
        </form>

        {/* Record Goods Receipt */}
        <form
          onSubmit={handleRecordReceipt}
          className="space-y-4 rounded-xl border border-slate-800 bg-[#0b1329] p-5"
        >
          <div className="flex items-center gap-2 text-base font-semibold text-white">
            <PackageCheck className="h-5 w-5 text-emerald-400" />
            Record Goods Receipt Checkpoint
          </div>
          <select
            required
            value={receiptForm.manifest_id}
            onChange={(e) => setReceiptForm({ ...receiptForm, manifest_id: e.target.value })}
            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
          >
            <option value="">Select Dispatch Manifest...</option>
            {manifests.map((m) => (
              <option key={m.id} value={m.id}>
                {m.manifest_number} (Shipment #{m.shipment_id} | Loaded: {m.loaded_qty})
              </option>
            ))}
          </select>

          {selectedReceiptRecon && (
            <div className="rounded-lg border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs text-slate-300">
              Loaded: <strong className="text-white">{selectedReceiptRecon.loaded_qty}</strong> ·
              Good: <strong className="text-emerald-400">{selectedReceiptRecon.total_good_received}</strong> ·
              Damaged: <strong className="text-amber-400">{selectedReceiptRecon.total_damaged_received}</strong> ·
              Remaining Open: <strong className="text-blue-300">{selectedReceiptRecon.remaining_qty}</strong>
            </div>
          )}

          <div className="grid grid-cols-3 gap-3">
            <input
              type="number"
              required
              min="0"
              placeholder="Good Qty *"
              value={receiptForm.good_received_qty}
              onChange={(e) =>
                setReceiptForm({ ...receiptForm, good_received_qty: e.target.value })
              }
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="number"
              min="0"
              placeholder="Damaged Qty"
              value={receiptForm.damaged_received_qty}
              onChange={(e) =>
                setReceiptForm({ ...receiptForm, damaged_received_qty: e.target.value })
              }
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="number"
              min="0"
              placeholder="Rejected Qty"
              value={receiptForm.rejected_qty}
              onChange={(e) =>
                setReceiptForm({ ...receiptForm, rejected_qty: e.target.value })
              }
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
          </div>
          <input
            type="text"
            placeholder="Discrepancy / Condition Notes"
            value={receiptForm.discrepancy_reason}
            onChange={(e) =>
              setReceiptForm({ ...receiptForm, discrepancy_reason: e.target.value })
            }
            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
          />
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={receiptForm.finalize_reconciliation}
              onChange={(e) =>
                setReceiptForm({ ...receiptForm, finalize_reconciliation: e.target.checked })
              }
            />
            Finalize reconciliation (classify unreceived balance as missing)
          </label>
          <button
            type="submit"
            className="w-full rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500"
          >
            Record Receipt & Credit Good Stock
          </button>
        </form>
      </div>

      {/* Reconciliation Records Table */}
      <div className="rounded-xl border border-slate-800 bg-[#0b1329] p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-white">Reconciliation Ledger</h2>
          <div className="flex flex-wrap items-center gap-3">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            >
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={discrepancyOnly}
                onChange={(e) => setDiscrepancyOnly(e.target.checked)}
              />
              Discrepancies only
            </label>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
                <th className="py-2 pr-4">Shipment</th>
                <th className="py-2 pr-4">Loaded</th>
                <th className="py-2 pr-4">Good</th>
                <th className="py-2 pr-4">Damaged</th>
                <th className="py-2 pr-4">Remaining</th>
                <th className="py-2 pr-4">Missing</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {records.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-6 text-center text-slate-500">
                    No reconciliation records found.
                  </td>
                </tr>
              ) : (
                records.map((rec) => (
                  <tr key={rec.id} className="hover:bg-slate-900/40">
                    <td className="py-2.5 pr-4 font-medium text-white">
                      Shipment #{rec.shipment_id}
                    </td>
                    <td className="py-2.5 pr-4 text-slate-300">{rec.loaded_qty}</td>
                    <td className="py-2.5 pr-4 text-emerald-400">{rec.total_good_received}</td>
                    <td className="py-2.5 pr-4 text-amber-400">{rec.total_damaged_received}</td>
                    <td className="py-2.5 pr-4 text-blue-300">{rec.remaining_qty}</td>
                    <td className="py-2.5 pr-4 text-rose-400">{rec.missing_qty}</td>
                    <td className="py-2.5 pr-4">
                      <StatusBadge variant={statusTone(rec.investigation_status)}>
                        {rec.investigation_status}
                      </StatusBadge>
                    </td>
                    <td className="py-2.5">
                      <button
                        type="button"
                        onClick={() => selectRecord(rec.id)}
                        className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-xs text-blue-300 hover:bg-slate-800"
                      >
                        <Search className="h-3.5 w-3.5" />
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Selected Reconciliation Detail & Investigation */}
      {selectedDetail && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-3 rounded-xl border border-slate-800 bg-[#0b1329] p-5">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-base font-semibold text-white">
                <CheckCircle2 className="h-5 w-5 text-blue-400" />
                Receipt Checkpoints (Shipment #{selectedDetail.shipment_id})
              </h3>
              <StatusBadge variant={statusTone(selectedDetail.investigation_status)}>
                {selectedDetail.investigation_status}
              </StatusBadge>
            </div>
            {(selectedDetail.manifest?.receipts || []).length === 0 ? (
              <p className="text-sm text-slate-400">No goods receipts recorded yet.</p>
            ) : (
              <div className="space-y-2">
                {selectedDetail.manifest.receipts.map((r) => (
                  <div
                    key={r.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/60 p-3 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-white">
                        {r.receipt_number} (#{r.receipt_sequence})
                      </p>
                      <p className="text-slate-400">
                        Good: {r.good_received_qty} | Damaged: {r.damaged_received_qty} | Status:{' '}
                        {r.verification_status}
                      </p>
                    </div>
                    {r.verification_status === 'VERIFIED' && (
                      <button
                        type="button"
                        onClick={() => handleReverseReceipt(r.id)}
                        className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-950/30 px-2.5 py-1 text-xs text-rose-200 hover:bg-rose-900/50"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        Reverse
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <form
            onSubmit={handleInvestigate}
            className="space-y-3 rounded-xl border border-slate-800 bg-[#0b1329] p-5"
          >
            <h3 className="flex items-center gap-2 text-base font-semibold text-white">
              <AlertTriangle className="h-5 w-5 text-amber-400" />
              Discrepancy Investigation & Resolution
            </h3>
            <select
              value={investigateForm.investigation_status}
              onChange={(e) =>
                setInvestigateForm({ ...investigateForm, investigation_status: e.target.value })
              }
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            >
              {INVESTIGATION_STATUS_CHOICES.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Verified Root Cause (e.g., transit_damage, short_shipped)"
              value={investigateForm.root_cause}
              onChange={(e) =>
                setInvestigateForm({ ...investigateForm, root_cause: e.target.value })
              }
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <textarea
              rows={3}
              placeholder="Investigation notes and audit findings..."
              value={investigateForm.investigation_notes}
              onChange={(e) =>
                setInvestigateForm({ ...investigateForm, investigation_notes: e.target.value })
              }
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <input
              type="text"
              placeholder="Evidence / Audit Reference"
              value={investigateForm.evidence_reference}
              onChange={(e) =>
                setInvestigateForm({ ...investigateForm, evidence_reference: e.target.value })
              }
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <button
              type="submit"
              className="w-full rounded-lg bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-500"
            >
              Update Investigation Status
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
