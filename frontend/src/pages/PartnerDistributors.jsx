import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Compass,
  Plus,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import Header from '../components/Header';
import Loading from '../components/Loading';
import StatusBadge from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import {
  acceptMySourcingRequest,
  approveSourcingRequest,
  cancelSourcingRequest,
  createSourcingRequest,
  discoverBackupDistributors,
  getDistributorInventory,
  getDistributors,
  getMyDistributorInventory,
  getMyDistributorProfile,
  getMyDistributorRequests,
  getSourcingRequests,
  registerDistributor,
  rejectMySourcingRequest,
  rejectSourcingRequest,
  updateDistributor,
  updateMyDistributorInventory,
  upsertDistributorInventory,
} from '../services/distributorService';
import { getProductsCatalog } from '../services/orderService';

export default function PartnerDistributors() {
  const { user } = useAuth();
  const isDistributor = user?.role === 'distributor';
  const isOperator = user?.role === 'admin' || user?.role === 'operator';

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  // Shared
  const [products, setProducts] = useState([]);
  const [requests, setRequests] = useState([]);

  // Operator state
  const [distributors, setDistributors] = useState([]);
  const [selectedDist, setSelectedDist] = useState(null);
  const [distInventory, setDistInventory] = useState([]);
  const [discoveryResult, setDiscoveryResult] = useState(null);
  const [discoveryForm, setDiscoveryForm] = useState({ product_id: '', required_qty: 100 });
  const [regForm, setRegForm] = useState({
    distributor_code: '',
    name: '',
    location: '',
    partnership_status: 'ACTIVE',
    reliability_score: 0.92,
  });

  // Distributor self-service state
  const [myProfile, setMyProfile] = useState(null);
  const [myInventory, setMyInventory] = useState([]);
  const [stockForm, setStockForm] = useState({
    product_id: '',
    physical_stock: 100,
    reserved_stock: 0,
    damaged_stock: 0,
    unit_price: '12.00',
    lead_time_days: 2,
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const prodData = await getProductsCatalog();
      setProducts(Array.isArray(prodData) ? prodData : []);

      if (isDistributor) {
        const [prof, inv, reqs] = await Promise.all([
          getMyDistributorProfile(),
          getMyDistributorInventory(),
          getMyDistributorRequests(),
        ]);
        setMyProfile(prof);
        setMyInventory(Array.isArray(inv) ? inv : []);
        setRequests(Array.isArray(reqs) ? reqs : []);
      } else if (isOperator) {
        const [dists, reqs] = await Promise.all([
          getDistributors(),
          getSourcingRequests(),
        ]);
        setDistributors(Array.isArray(dists) ? dists : []);
        setRequests(Array.isArray(reqs) ? reqs : []);
      }
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load distributor data');
    } finally {
      setLoading(false);
    }
  }, [isDistributor, isOperator]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSelectDistributor = async (dist) => {
    setSelectedDist(dist);
    try {
      const inv = await getDistributorInventory(dist.id);
      setDistInventory(Array.isArray(inv) ? inv : []);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load distributor inventory');
    }
  };

  const handleRegisterDistributor = async (e) => {
    e.preventDefault();
    setError('');
    setSuccessMsg('');
    try {
      const created = await registerDistributor({
        ...regForm,
        reliability_score: Number(regForm.reliability_score),
      });
      setRegForm({
        distributor_code: '',
        name: '',
        location: '',
        partnership_status: 'ACTIVE',
        reliability_score: 0.92,
      });
      setSuccessMsg(`Registered partner distributor ${created.name} (${created.distributor_code}).`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Distributor registration failed');
    }
  };

  const handleToggleDistributorStatus = async (dist, nextStatus) => {
    setError('');
    setSuccessMsg('');
    try {
      const updated = await updateDistributor(dist.id, { partnership_status: nextStatus });
      setSuccessMsg(`Updated ${updated.name} status to ${updated.partnership_status}.`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Status update failed');
    }
  };

  const handleDiscover = async (e) => {
    e.preventDefault();
    setError('');
    setSuccessMsg('');
    try {
      const res = await discoverBackupDistributors({
        product_id: Number(discoveryForm.product_id),
        required_qty: Number(discoveryForm.required_qty),
      });
      setDiscoveryResult(res);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Backup distributor discovery failed');
    }
  };

  const handleProposeSourcing = async (cand) => {
    setError('');
    setSuccessMsg('');
    try {
      const created = await createSourcingRequest({
        distributor_inventory_id: cand.distributor_inventory_id,
        requested_qty: cand.recommended_fulfill_qty || cand.available_stock,
      });
      setSuccessMsg(`Created backup sourcing proposal ${created.request_code} (PENDING_APPROVAL).`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to create sourcing request');
    }
  };

  const handleOperatorDecision = async (reqId, action) => {
    setError('');
    setSuccessMsg('');
    try {
      if (action === 'approve') await approveSourcingRequest(reqId);
      else if (action === 'reject') await rejectSourcingRequest(reqId, 'Rejected by operator');
      else if (action === 'cancel') await cancelSourcingRequest(reqId, 'Cancelled by operator');
      setSuccessMsg(`Sourcing request #${reqId} updated (${action}).`);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || `Failed to ${action} request`);
    }
  };

  const handleDistributorStockUpdate = async (e) => {
    e.preventDefault();
    setError('');
    setSuccessMsg('');
    try {
      const payload = {
        product_id: Number(stockForm.product_id),
        physical_stock: Number(stockForm.physical_stock),
        reserved_stock: Number(stockForm.reserved_stock),
        damaged_stock: Number(stockForm.damaged_stock),
        unit_price: stockForm.unit_price,
        lead_time_days: Number(stockForm.lead_time_days),
        verify_now: true,
      };
      if (isDistributor) {
        await updateMyDistributorInventory(payload);
      } else if (selectedDist) {
        await upsertDistributorInventory(selectedDist.id, payload);
        await handleSelectDistributor(selectedDist);
      }
      setSuccessMsg('Distributor inventory updated and verified.');
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Stock update failed');
    }
  };

  const handleDistributorResponse = async (req, accept, partial = false) => {
    setError('');
    setSuccessMsg('');
    try {
      if (accept) {
        const qty = partial ? Math.max(1, Math.floor(req.requested_qty / 2)) : req.requested_qty;
        await acceptMySourcingRequest(req.id, { accepted_qty: qty });
        setSuccessMsg(`Accepted & reserved ${qty} units for ${req.request_code}.`);
      } else {
        await rejectMySourcingRequest(req.id, 'Rejected by partner distributor');
        setSuccessMsg(`Rejected sourcing request ${req.request_code}.`);
      }
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Distributor response failed');
    }
  };

  if (loading && distributors.length === 0 && !myProfile) {
    return (
      <div className="min-h-screen bg-[#060b16] text-slate-100">
        <Header title="Partner Distributors & Backup Sourcing" />
        <Loading message="Loading partner distributor network..." />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#060b16] text-slate-100">
      <Header
        title={isDistributor ? 'Partner Distributor Portal' : 'Partner Distributor Registry & Backup Sourcing'}
        subtitle="Verified backup stock availability, transparent ranking, human approval & atomic reservations"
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

        {/* Operator View */}
        {isOperator && (
          <>
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
              {/* Registry Table */}
              <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 lg:col-span-2">
                <div className="mb-4 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Building2 className="h-5 w-5 text-blue-400" />
                    <h2 className="text-base font-semibold text-white">
                      Registered Partner Distributors
                    </h2>
                  </div>
                  <button
                    type="button"
                    onClick={loadData}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Refresh
                  </button>
                </div>

                {distributors.length === 0 ? (
                  <p className="py-6 text-center text-sm text-slate-400">
                    No partner distributors registered yet.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-800 text-slate-400">
                          <th className="py-2 pr-3">Code</th>
                          <th className="py-2 pr-3">Name</th>
                          <th className="py-2 pr-3">Location</th>
                          <th className="py-2 pr-3">Reliability</th>
                          <th className="py-2 pr-3">Status</th>
                          <th className="py-2 text-right">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {distributors.map((d) => (
                          <tr
                            key={d.id}
                            onClick={() => handleSelectDistributor(d)}
                            className={`cursor-pointer hover:bg-slate-800/40 ${
                              selectedDist?.id === d.id ? 'bg-blue-950/30' : ''
                            }`}
                          >
                            <td className="py-2.5 pr-3 font-mono text-blue-300">
                              {d.distributor_code}
                            </td>
                            <td className="py-2.5 pr-3 font-medium text-white">{d.name}</td>
                            <td className="py-2.5 pr-3 text-slate-300">{d.location}</td>
                            <td className="py-2.5 pr-3 text-emerald-300">
                              {(d.reliability_score * 100).toFixed(0)}%
                            </td>
                            <td className="py-2.5 pr-3">
                              <StatusBadge status={d.partnership_status} />
                            </td>
                            <td
                              className="py-2.5 text-right"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {d.partnership_status !== 'ACTIVE' ? (
                                <button
                                  type="button"
                                  onClick={() => handleToggleDistributorStatus(d, 'ACTIVE')}
                                  className="rounded border border-emerald-500/40 px-2 py-1 text-[11px] text-emerald-300 hover:bg-emerald-950/50"
                                >
                                  Activate
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => handleToggleDistributorStatus(d, 'SUSPENDED')}
                                  className="rounded border border-rose-500/40 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-950/50"
                                >
                                  Suspend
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

              {/* Register Distributor Form */}
              <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
                <div className="mb-4 flex items-center gap-2">
                  <Plus className="h-5 w-5 text-indigo-400" />
                  <h2 className="text-base font-semibold text-white">Register Distributor</h2>
                </div>
                <form onSubmit={handleRegisterDistributor} className="space-y-3 text-xs">
                  <input
                    required
                    placeholder="Distributor Code (e.g. DIST-BLR-01)"
                    value={regForm.distributor_code}
                    onChange={(e) =>
                      setRegForm((f) => ({ ...f, distributor_code: e.target.value }))
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                  />
                  <input
                    required
                    placeholder="Business Name"
                    value={regForm.name}
                    onChange={(e) => setRegForm((f) => ({ ...f, name: e.target.value }))}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                  />
                  <input
                    required
                    placeholder="Location / City"
                    value={regForm.location}
                    onChange={(e) => setRegForm((f) => ({ ...f, location: e.target.value }))}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                  />
                  <button
                    type="submit"
                    className="w-full rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-500"
                  >
                    Register Partner
                  </button>
                </form>
              </section>
            </div>

            {/* Discovery Engine */}
            <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
              <div className="mb-4 flex items-center gap-2">
                <Compass className="h-5 w-5 text-cyan-400" />
                <h2 className="text-base font-semibold text-white">
                  Backup Distributor Discovery & Partial Sourcing Engine
                </h2>
              </div>
              <form onSubmit={handleDiscover} className="mb-4 flex flex-wrap items-end gap-3 text-xs">
                <div>
                  <label className="mb-1 block text-slate-400">Product</label>
                  <select
                    required
                    value={discoveryForm.product_id}
                    onChange={(e) =>
                      setDiscoveryForm((f) => ({ ...f, product_id: e.target.value }))
                    }
                    className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                  >
                    <option value="">Select product...</option>
                    {products.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.sku} — {p.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-slate-400">Required Shortage Qty</label>
                  <input
                    type="number"
                    min={1}
                    value={discoveryForm.required_qty}
                    onChange={(e) =>
                      setDiscoveryForm((f) => ({ ...f, required_qty: e.target.value }))
                    }
                    className="w-36 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                  />
                </div>
                <button
                  type="submit"
                  className="rounded-lg bg-cyan-600 px-4 py-2 font-semibold text-white hover:bg-cyan-500"
                >
                  Discover & Rank
                </button>
              </form>

              {discoveryResult && (
                <div className="space-y-3 text-xs">
                  <p className="text-slate-300">
                    Fulfillable:{' '}
                    <span className="font-semibold text-emerald-400">
                      {discoveryResult.total_fulfillable_qty}
                    </span>{' '}
                    / {discoveryResult.required_qty} units · Remaining Shortage:{' '}
                    <span className="font-semibold text-amber-400">
                      {discoveryResult.remaining_shortage_qty}
                    </span>
                  </p>
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    {discoveryResult.recommended_plan?.map((cand) => (
                      <div
                        key={cand.distributor_inventory_id}
                        className="rounded-lg border border-slate-800 bg-[#0f1a31] p-3.5"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-white">
                            {cand.distributor_name} ({cand.distributor_code})
                          </span>
                          <span className="font-mono text-cyan-300">
                            Score: {cand.ranking_score}
                          </span>
                        </div>
                        <p className="mt-1 text-slate-300">
                          Recommend: <strong>{cand.recommended_fulfill_qty}</strong> /{' '}
                          {cand.available_stock} avail · ${cand.unit_price}/unit ·{' '}
                          {cand.lead_time_days}d lead
                        </p>
                        {cand.limitations?.length > 0 && (
                          <p className="mt-1 text-[11px] text-amber-300">
                            Note: {cand.limitations.join(' ')}
                          </p>
                        )}
                        <button
                          type="button"
                          onClick={() => handleProposeSourcing(cand)}
                          className="mt-2.5 rounded bg-blue-600 px-3 py-1 text-[11px] font-medium text-white hover:bg-blue-500"
                        >
                          Propose Backup Request
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>
          </>
        )}

        {/* Distributor Self-Service Profile & Inventory Update */}
        {isDistributor && myProfile && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 lg:col-span-2">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-base font-semibold text-white">
                  {myProfile.name} ({myProfile.distributor_code})
                </h2>
                <StatusBadge status={myProfile.partnership_status} />
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-2 pr-3">SKU</th>
                      <th className="py-2 pr-3">Physical</th>
                      <th className="py-2 pr-3">Reserved</th>
                      <th className="py-2 pr-3">Damaged</th>
                      <th className="py-2 pr-3">Available</th>
                      <th className="py-2">Verified</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {myInventory.map((row) => (
                      <tr key={row.id}>
                        <td className="py-2 pr-3 font-mono text-blue-300">{row.sku}</td>
                        <td className="py-2 pr-3">{row.physical_stock}</td>
                        <td className="py-2 pr-3 text-amber-300">{row.reserved_stock}</td>
                        <td className="py-2 pr-3 text-rose-300">{row.damaged_stock}</td>
                        <td className="py-2 pr-3 font-semibold text-emerald-400">
                          {row.available_stock}
                        </td>
                        <td className="py-2 text-slate-400">
                          {row.is_stale ? 'Stale' : 'Fresh'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
              <h2 className="mb-3 text-base font-semibold text-white">Update & Verify Stock</h2>
              <form onSubmit={handleDistributorStockUpdate} className="space-y-3 text-xs">
                <select
                  required
                  value={stockForm.product_id}
                  onChange={(e) => setStockForm((f) => ({ ...f, product_id: e.target.value }))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                >
                  <option value="">Select product...</option>
                  {products.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.sku} — {p.name}
                    </option>
                  ))}
                </select>
                <input
                  type="number"
                  min={0}
                  placeholder="Physical Stock"
                  value={stockForm.physical_stock}
                  onChange={(e) =>
                    setStockForm((f) => ({ ...f, physical_stock: e.target.value }))
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                />
                <button
                  type="submit"
                  className="w-full rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-500"
                >
                  Save & Verify Stock
                </button>
              </form>
            </section>
          </div>
        )}

        {/* Sourcing Requests Table (Operator Approval / Distributor Acceptance) */}
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5">
          <div className="mb-4 flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-emerald-400" />
            <h2 className="text-base font-semibold text-white">
              Backup Sourcing Requests
            </h2>
          </div>
          {requests.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-400">
              No backup sourcing requests found.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-3">Code</th>
                    <th className="py-2 pr-3">Distributor</th>
                    <th className="py-2 pr-3">SKU</th>
                    <th className="py-2 pr-3">Requested / Reserved</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {requests.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2.5 pr-3 font-mono text-blue-300">{r.request_code}</td>
                      <td className="py-2.5 pr-3 text-white">{r.distributor_name}</td>
                      <td className="py-2.5 pr-3 text-slate-300">{r.sku}</td>
                      <td className="py-2.5 pr-3">
                        {r.requested_qty} / <span className="text-emerald-400">{r.allocated_qty}</span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge status={r.status} />
                      </td>
                      <td className="py-2.5 text-right space-x-2">
                        {isOperator && r.status === 'PENDING_APPROVAL' && (
                          <>
                            <button
                              type="button"
                              onClick={() => handleOperatorDecision(r.id, 'approve')}
                              className="rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-500"
                            >
                              Approve & Send
                            </button>
                            <button
                              type="button"
                              onClick={() => handleOperatorDecision(r.id, 'reject')}
                              className="rounded border border-rose-500/40 px-2.5 py-1 text-[11px] text-rose-300 hover:bg-rose-950/60"
                            >
                              Reject
                            </button>
                          </>
                        )}
                        {isOperator && ['SENT_TO_DISTRIBUTOR', 'RESERVED'].includes(r.status) && (
                          <button
                            type="button"
                            onClick={() => handleOperatorDecision(r.id, 'cancel')}
                            className="rounded border border-slate-600 px-2.5 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
                          >
                            Cancel
                          </button>
                        )}
                        {isDistributor && ['APPROVED', 'SENT_TO_DISTRIBUTOR'].includes(r.status) && (
                          <>
                            <button
                              type="button"
                              onClick={() => handleDistributorResponse(r, true, false)}
                              className="rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-500"
                            >
                              Accept Full
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDistributorResponse(r, false)}
                              className="inline-flex items-center gap-1 rounded border border-rose-500/40 px-2.5 py-1 text-[11px] text-rose-300 hover:bg-rose-950/60"
                            >
                              <XCircle className="h-3 w-3" />
                              Reject
                            </button>
                          </>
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
