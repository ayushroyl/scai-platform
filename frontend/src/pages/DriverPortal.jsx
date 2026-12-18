import {
  AlertTriangle,
  CheckCircle2,
  FileWarning,
  LocateFixed,
  MapPin,
  PauseCircle,
  Play,
  RefreshCw,
  Truck,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import LiveTrackingPanel from '../components/LiveTrackingPanel';
import Loading from '../components/Loading';
import StatusBadge from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import {
  getMyDriverReports,
  reportDriverIncident,
  uploadIncidentEvidence,
} from '../services/disruptionService';
import {
  confirmShipmentLoading,
  getShipments,
  pushGpsLocation,
  startGpsTracking,
  stopGpsTracking,
  updateShipmentStatus,
} from '../services/shipmentService';

const INCIDENT_CATEGORIES = [
  { value: 'FLOOD', label: 'Flooding' },
  { value: 'LANDSLIDE', label: 'Landslide' },
  { value: 'ROAD_CLOSURE', label: 'Road Closure' },
  { value: 'ACCIDENT', label: 'Accident' },
  { value: 'FIRE', label: 'Fire' },
  { value: 'VEHICLE_BREAKDOWN', label: 'Vehicle Breakdown' },
  { value: 'CARGO_DAMAGE', label: 'Cargo Damage' },
  { value: 'CARGO_LOSS', label: 'Cargo Loss / Missing Goods' },
  { value: 'THEFT', label: 'Theft' },
  { value: 'SEVERE_WEATHER', label: 'Severe Weather' },
  { value: 'OTHER', label: 'Other Transportation Emergency' },
];

export default function DriverPortal() {
  const { user } = useAuth();
  const [shipments, setShipments] = useState([]);
  const [myReports, setMyReports] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [remarks, setRemarks] = useState('');

  // Stage 6 Pre-Dispatch Loading Confirmation state
  const [showLoadingForm, setShowLoadingForm] = useState(false);
  const [loadingForm, setLoadingForm] = useState({
    loaded_qty: '',
    damaged_qty: '0',
    missing_qty: '0',
    remarks: '',
  });

  // Stage 3 Driver Incident Form state
  const [showIncidentForm, setShowIncidentForm] = useState(false);
  const [incidentFile, setIncidentFile] = useState(null);
  const [incidentForm, setIncidentForm] = useState({
    category: 'ROAD_CLOSURE',
    severity_level: 'HIGH',
    title: '',
    description: '',
    location_status: 'MANUAL',
    affected_location: '',
    latitude: '',
    longitude: '',
    occurred_at: '',
    cargo_affected: false,
    can_continue: true,
    reported_affected_qty: '0',
    is_synthetic: false,
  });

  const loadAssigned = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [res, reports] = await Promise.all([
        getShipments(),
        getMyDriverReports().catch(() => []),
      ]);
      const rows = Array.isArray(res?.data) ? res.data : [];
      setShipments(rows);
      setMyReports(Array.isArray(reports) ? reports : []);
      setSelectedId((prev) =>
        rows.some((s) => s.id === prev) ? prev : rows[0]?.id ?? null
      );
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load assigned shipments.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAssigned();
  }, [loadAssigned]);

  const selected = useMemo(
    () => shipments.find((s) => s.id === selectedId) || shipments[0] || null,
    [shipments, selectedId]
  );

  const handleStatusChange = async (newStatus, defaultLocation, defaultRemarks) => {
    if (!selected) return;
    setBusyAction(true);
    setError('');
    setMessage('');
    try {
      await updateShipmentStatus(selected.id, {
        status: newStatus,
        location: defaultLocation || selected.currentLocation,
        remarks: remarks.trim() || defaultRemarks,
      });
      setRemarks('');
      setMessage(`Shipment ${selected.id} updated to ${newStatus}.`);
      await loadAssigned();
    } catch (err) {
      setError(err?.response?.data?.detail || `Failed to update status to ${newStatus}.`);
    } finally {
      setBusyAction(false);
    }
  };

  const handleToggleGps = async () => {
    if (!selected) return;
    setBusyAction(true);
    setError('');
    setMessage('');
    try {
      if (selected.gps_tracking_active) {
        await stopGpsTracking(selected.id);
        setMessage(`GPS sharing stopped for ${selected.id}.`);
      } else {
        await startGpsTracking(selected.id);
        if (navigator.geolocation) {
          navigator.geolocation.getCurrentPosition(
            async (pos) => {
              try {
                await pushGpsLocation(selected.id, {
                  latitude: pos.coords.latitude,
                  longitude: pos.coords.longitude,
                  accuracy_meters: pos.coords.accuracy,
                  source: 'BROWSER_GEOLOCATION',
                });
                await loadAssigned();
              } catch {
                // Keep active state; LiveTrackingPanel handles periodic polling/errors
              }
            },
            () => {
              setError('Device GPS permission denied. GPS sharing enabled without initial fix.');
            }
          );
        }
        setMessage(`GPS sharing enabled for ${selected.id}.`);
      }
      await loadAssigned();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to toggle GPS sharing.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleUseGpsForIncident = () => {
    setError('');
    if (!navigator.geolocation) {
      setError('Device geolocation is unavailable. Use Manual or Unknown location.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setIncidentForm((prev) => ({
          ...prev,
          location_status: 'GPS',
          latitude: pos.coords.latitude.toFixed(6),
          longitude: pos.coords.longitude.toFixed(6),
          affected_location:
            prev.affected_location ||
            `GPS (${pos.coords.latitude.toFixed(4)}, ${pos.coords.longitude.toFixed(4)})`,
        }));
      },
      () => {
        setError('GPS permission denied. Please enter the location manually or mark it unknown.');
      }
    );
  };

  const handleSubmitIncident = async (e) => {
    e.preventDefault();
    if (!selected?.backendId) {
      setError('Cannot report incident: shipment backend ID unavailable.');
      return;
    }
    if (incidentForm.title.trim().length < 3 || incidentForm.description.trim().length < 5) {
      setError('Please enter a short title (min 3 chars) and detailed description (min 5 chars).');
      return;
    }
    if (!window.confirm(`Submit ${incidentForm.severity_level} ${incidentForm.category} incident report for ${selected.id}?`)) {
      return;
    }
    setBusyAction(true);
    setError('');
    setMessage('');
    try {
      const lat = incidentForm.latitude !== '' ? Number(incidentForm.latitude) : null;
      const lng = incidentForm.longitude !== '' ? Number(incidentForm.longitude) : null;
      const created = await reportDriverIncident({
        shipment_id: selected.backendId,
        category: incidentForm.category,
        severity_level: incidentForm.severity_level,
        title: incidentForm.title.trim(),
        description: incidentForm.description.trim(),
        location_status: incidentForm.location_status,
        affected_location:
          incidentForm.location_status === 'UNKNOWN'
            ? 'Location unknown/unavailable'
            : incidentForm.affected_location.trim() || selected.currentLocation,
        latitude: lat,
        longitude: lng,
        occurred_at: incidentForm.occurred_at
          ? new Date(incidentForm.occurred_at).toISOString()
          : undefined,
        cargo_affected: incidentForm.cargo_affected,
        can_continue: incidentForm.can_continue,
        reported_affected_qty: incidentForm.cargo_affected
          ? Number(incidentForm.reported_affected_qty || 0)
          : 0,
        is_synthetic: incidentForm.is_synthetic,
        idempotency_key: `drv-ui-${selected.backendId}-${Date.now()}`,
      });
      if (incidentFile && created?.id) {
        await uploadIncidentEvidence(created.id, incidentFile);
      }
      setMessage(`Incident ${created.disruption_code} submitted and authorised operators alerted.`);
      setShowIncidentForm(false);
      setIncidentFile(null);
      setIncidentForm((prev) => ({
        ...prev,
        title: '',
        description: '',
        affected_location: '',
        latitude: '',
        longitude: '',
        reported_affected_qty: '0',
      }));
      await loadAssigned();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to submit incident report.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleConfirmLoading = async (e) => {
    e.preventDefault();
    if (!selected) return;
    setBusyAction(true);
    setError('');
    setMessage('');
    try {
      const loaded = Number(loadingForm.loaded_qty || selected.quantity);
      const damaged = Number(loadingForm.damaged_qty || 0);
      const missing = Number(loadingForm.missing_qty || 0);
      await confirmShipmentLoading(selected.id, {
        loaded_qty: loaded,
        damaged_qty: damaged,
        missing_qty: missing,
        location: selected.origin,
        remarks: loadingForm.remarks.trim() || undefined,
      });
      setMessage(`Loading confirmed for ${selected.id}: loaded=${loaded}, damaged=${damaged}, missing=${missing}.`);
      setShowLoadingForm(false);
      setLoadingForm({ loaded_qty: '', damaged_qty: '0', missing_qty: '0', remarks: '' });
      await loadAssigned();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to confirm loading.');
    } finally {
      setBusyAction(false);
    }
  };

  if (loading) {
    return <Loading message="Loading assigned driver journeys..." />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <Truck className="h-6 w-6 text-blue-400" />
            Driver Portal
          </h1>
          <p className="text-sm text-slate-400">
            Signed in as <span className="text-slate-200 font-medium">{user?.username}</span> — Manage your assigned shipments, journey checkpoints, and opt-in GPS sharing.
          </p>
        </div>
        <button
          type="button"
          onClick={loadAssigned}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800"
        >
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {message && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {message}
        </div>
      )}

      {shipments.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-8 text-center">
          <Truck className="mx-auto h-10 w-10 text-slate-500" />
          <h2 className="mt-3 text-lg font-semibold text-white">No Assigned Shipments</h2>
          <p className="mt-1 text-sm text-slate-400">
            You do not have any shipments assigned to your driver account yet.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-3">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
              Assigned Shipments ({shipments.length})
            </h2>
            {shipments.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => setSelectedId(s.id)}
                className={`w-full rounded-xl border p-4 text-left transition ${
                  selected?.id === s.id
                    ? 'border-blue-500/60 bg-blue-950/30'
                    : 'border-slate-800 bg-slate-900/70 hover:border-slate-700'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm font-semibold text-white">
                    {s.id}
                  </span>
                  <StatusBadge status={s.status} />
                </div>
                <p className="mt-1 text-sm text-slate-300">{s.product}</p>
                <p className="mt-1 flex items-center gap-1 text-xs text-slate-400">
                  <MapPin className="h-3.5 w-3.5 text-slate-500" />
                  {s.origin} → {s.destination}
                </p>
              </button>
            ))}
          </div>

          <div className="space-y-6 lg:col-span-2">
            {selected && (
              <>
                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h3 className="text-lg font-semibold text-white">
                        {selected.id} — {selected.product} ({selected.quantity} units)
                      </h3>
                      <p className="text-xs text-slate-400">
                        Route: {selected.origin} → {selected.destination}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={handleToggleGps}
                      className={`inline-flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium transition ${
                        selected.gps_tracking_active
                          ? 'bg-emerald-600/20 text-emerald-300 border border-emerald-500/40 hover:bg-emerald-600/30'
                          : 'bg-slate-800 text-slate-200 border border-slate-700 hover:bg-slate-700'
                      }`}
                    >
                      <LocateFixed className="h-4 w-4" />
                      {selected.gps_tracking_active ? 'Stop GPS Sharing' : 'Start GPS Sharing'}
                    </button>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-slate-400 mb-1">
                      Driver Checkpoint / Delay Remarks (optional)
                    </label>
                    <input
                      type="text"
                      value={remarks}
                      onChange={(e) => setRemarks(e.target.value)}
                      placeholder="e.g., Loaded at Bengaluru hub, resting at Hassan, arrived at Mangaluru"
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none"
                    />
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busyAction || !['CREATED', 'DISPATCHED'].includes(selected.rawStatus)}
                      onClick={() => {
                        setLoadingForm((prev) => ({
                          ...prev,
                          loaded_qty: String(selected.quantity ?? 0),
                        }));
                        setShowLoadingForm((v) => !v);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-600/20 px-3 py-2 text-xs font-medium text-cyan-200 hover:bg-cyan-600/30 disabled:opacity-40"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {showLoadingForm ? 'Close Loading Form' : 'Pre-Dispatch Loading Check'}
                    </button>
                    <button
                      type="button"
                      disabled={busyAction || selected.rawStatus !== 'CREATED'}
                      onClick={() =>
                        handleStatusChange('DISPATCHED', selected.origin, 'Goods loaded and dispatched by driver')
                      }
                      className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-medium text-white hover:bg-blue-500 disabled:opacity-40"
                    >
                      <Play className="h-3.5 w-3.5" />
                      Confirm Loaded & Dispatch
                    </button>
                    <button
                      type="button"
                      disabled={busyAction || !['DISPATCHED', 'DELAYED'].includes(selected.rawStatus)}
                      onClick={() =>
                        handleStatusChange('IN_TRANSIT', selected.currentLocation, 'Journey in transit')
                      }
                      className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-40"
                    >
                      <Truck className="h-3.5 w-3.5" />
                      Mark In Transit
                    </button>
                    <button
                      type="button"
                      disabled={busyAction || !['DISPATCHED', 'IN_TRANSIT', 'OUT_FOR_DELIVERY'].includes(selected.rawStatus)}
                      onClick={() =>
                        handleStatusChange('DELAYED', selected.currentLocation, 'Driver resting / route delay reported')
                      }
                      className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-2 text-xs font-medium text-white hover:bg-amber-500 disabled:opacity-40"
                    >
                      <PauseCircle className="h-3.5 w-3.5" />
                      Report Rest / Delay
                    </button>
                    <button
                      type="button"
                      disabled={busyAction || !['IN_TRANSIT', 'OUT_FOR_DELIVERY', 'DELAYED'].includes(selected.rawStatus)}
                      onClick={() =>
                        handleStatusChange('ARRIVED', selected.destination, 'Vehicle arrived at destination; awaiting authorised goods receipt & reconciliation')
                      }
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-40"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Report Arrival (ARRIVED)
                    </button>
                  </div>
                  {selected.rawStatus === 'ARRIVED' && (
                    <div className="rounded-lg border border-blue-500/30 bg-blue-950/30 px-3 py-2 text-xs text-blue-200">
                      Arrival reported (<strong>ARRIVED</strong>). Final completion (<strong>DELIVERED</strong>) requires authorised operator/receiver goods receipt and reconciliation.
                    </div>
                  )}

                  {showLoadingForm && (
                    <form
                      onSubmit={handleConfirmLoading}
                      className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 p-4 space-y-3"
                    >
                      <h4 className="text-sm font-semibold text-cyan-200">
                        Pre-Dispatch Loading Confirmation ({selected.id})
                      </h4>
                      <p className="text-xs text-slate-400">
                        Record actual loaded, damaged, or missing units before dispatch (total cannot exceed {selected.quantity} units).
                      </p>
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                        <div>
                          <label className="block text-xs text-slate-400 mb-1">Loaded Qty</label>
                          <input
                            type="number"
                            min="0"
                            max={selected.quantity}
                            required
                            value={loadingForm.loaded_qty}
                            onChange={(e) => setLoadingForm({ ...loadingForm, loaded_qty: e.target.value })}
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-xs text-slate-400 mb-1">Damaged Qty</label>
                          <input
                            type="number"
                            min="0"
                            max={selected.quantity}
                            value={loadingForm.damaged_qty}
                            onChange={(e) => setLoadingForm({ ...loadingForm, damaged_qty: e.target.value })}
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-xs text-slate-400 mb-1">Missing Qty</label>
                          <input
                            type="number"
                            min="0"
                            max={selected.quantity}
                            value={loadingForm.missing_qty}
                            onChange={(e) => setLoadingForm({ ...loadingForm, missing_qty: e.target.value })}
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                          />
                        </div>
                      </div>
                      <div>
                        <label className="block text-xs text-slate-400 mb-1">Loading Notes (optional)</label>
                        <input
                          type="text"
                          value={loadingForm.remarks}
                          onChange={(e) => setLoadingForm({ ...loadingForm, remarks: e.target.value })}
                          placeholder="e.g., Seal #4421 applied, pallet count verified"
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                        />
                      </div>
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => setShowLoadingForm(false)}
                          className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          disabled={busyAction}
                          className="rounded-lg bg-cyan-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-cyan-500 disabled:opacity-50"
                        >
                          Submit Loading Confirmation
                        </button>
                      </div>
                    </form>
                  )}

                  <div className="border-t border-slate-800 pt-3 flex items-center justify-between">
                    <span className="text-xs text-slate-400">
                      Experiencing a calamity, breakdown, or cargo emergency?
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowIncidentForm((v) => !v)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-600/20 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-600/30"
                    >
                      <AlertTriangle className="h-3.5 w-3.5" />
                      {showIncidentForm ? 'Hide Incident Form' : 'Report Incident / Calamity'}
                    </button>
                  </div>

                  {showIncidentForm && (
                    <form onSubmit={handleSubmitIncident} className="rounded-xl border border-rose-500/30 bg-slate-950/70 p-4 space-y-3 text-xs">
                      <h4 className="font-semibold text-rose-200 flex items-center gap-1.5">
                        <FileWarning className="h-4 w-4" />
                        Report Disruption for {selected.id}
                      </h4>
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <div>
                          <label className="block text-slate-400 mb-1">Incident Category</label>
                          <select
                            value={incidentForm.category}
                            onChange={(e) => setIncidentForm((f) => ({ ...f, category: e.target.value }))}
                            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                          >
                            {INCIDENT_CATEGORIES.map((c) => (
                              <option key={c.value} value={c.value}>{c.label}</option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Severity</label>
                          <select
                            value={incidentForm.severity_level}
                            onChange={(e) => setIncidentForm((f) => ({ ...f, severity_level: e.target.value }))}
                            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                          >
                            {['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'].map((s) => (
                              <option key={s} value={s}>{s}</option>
                            ))}
                          </select>
                        </div>
                      </div>

                      <div>
                        <label className="block text-slate-400 mb-1">Short Incident Title</label>
                        <input
                          type="text"
                          required
                          minLength={3}
                          maxLength={200}
                          value={incidentForm.title}
                          onChange={(e) => setIncidentForm((f) => ({ ...f, title: e.target.value }))}
                          placeholder="e.g., Landslide blocking Shiradi Ghat highway"
                          className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                        />
                      </div>

                      <div>
                        <label className="block text-slate-400 mb-1">Detailed Description</label>
                        <textarea
                          rows={3}
                          required
                          minLength={5}
                          maxLength={2000}
                          value={incidentForm.description}
                          onChange={(e) => setIncidentForm((f) => ({ ...f, description: e.target.value }))}
                          placeholder="Describe road condition, vehicle status, safety risks, and cargo condition..."
                          className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                        />
                      </div>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <div>
                          <label className="block text-slate-400 mb-1">Location Mode</label>
                          <div className="flex gap-1.5">
                            {['GPS', 'MANUAL', 'UNKNOWN'].map((m) => (
                              <button
                                key={m}
                                type="button"
                                onClick={() =>
                                  m === 'GPS'
                                    ? handleUseGpsForIncident()
                                    : setIncidentForm((f) => ({ ...f, location_status: m }))
                                }
                                className={`rounded px-2 py-1 text-[11px] font-medium border ${
                                  incidentForm.location_status === m
                                    ? 'border-blue-500 bg-blue-600/20 text-blue-200'
                                    : 'border-slate-700 bg-slate-900 text-slate-300'
                                }`}
                              >
                                {m === 'GPS' ? 'Use GPS' : m === 'MANUAL' ? 'Manual' : 'Unknown'}
                              </button>
                            ))}
                          </div>
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Incident Date & Time (optional)</label>
                          <input
                            type="datetime-local"
                            value={incidentForm.occurred_at}
                            onChange={(e) => setIncidentForm((f) => ({ ...f, occurred_at: e.target.value }))}
                            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                          />
                        </div>
                      </div>

                      {incidentForm.location_status !== 'UNKNOWN' && (
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                          <div className="sm:col-span-1">
                            <label className="block text-slate-400 mb-1">Incident Location</label>
                            <input
                              type="text"
                              value={incidentForm.affected_location}
                              onChange={(e) => setIncidentForm((f) => ({ ...f, affected_location: e.target.value }))}
                              placeholder="Town / highway km"
                              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                            />
                          </div>
                          <div>
                            <label className="block text-slate-400 mb-1">Latitude (optional)</label>
                            <input
                              type="number"
                              step="any"
                              value={incidentForm.latitude}
                              onChange={(e) => setIncidentForm((f) => ({ ...f, latitude: e.target.value }))}
                              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                            />
                          </div>
                          <div>
                            <label className="block text-slate-400 mb-1">Longitude (optional)</label>
                            <input
                              type="number"
                              step="any"
                              value={incidentForm.longitude}
                              onChange={(e) => setIncidentForm((f) => ({ ...f, longitude: e.target.value }))}
                              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                            />
                          </div>
                        </div>
                      )}

                      <div className="flex flex-wrap items-center gap-4">
                        <label className="inline-flex items-center gap-1.5 text-slate-300">
                          <input
                            type="checkbox"
                            checked={incidentForm.cargo_affected}
                            onChange={(e) => setIncidentForm((f) => ({ ...f, cargo_affected: e.target.checked }))}
                          />
                          Cargo Affected
                        </label>
                        <label className="inline-flex items-center gap-1.5 text-slate-300">
                          <input
                            type="checkbox"
                            checked={incidentForm.can_continue}
                            onChange={(e) => setIncidentForm((f) => ({ ...f, can_continue: e.target.checked }))}
                          />
                          Truck Can Continue
                        </label>
                        <label className="inline-flex items-center gap-1.5 text-amber-300">
                          <input
                            type="checkbox"
                            checked={incidentForm.is_synthetic}
                            onChange={(e) => setIncidentForm((f) => ({ ...f, is_synthetic: e.target.checked }))}
                          />
                          Mark as Simulated Drill
                        </label>
                      </div>

                      {incidentForm.cargo_affected && (
                        <div>
                          <label className="block text-slate-400 mb-1">Estimated Affected Quantity</label>
                          <input
                            type="number"
                            min={0}
                            value={incidentForm.reported_affected_qty}
                            onChange={(e) => setIncidentForm((f) => ({ ...f, reported_affected_qty: e.target.value }))}
                            className="w-40 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                          />
                        </div>
                      )}

                      <div>
                        <label className="block text-slate-400 mb-1">Optional Photo / PDF Evidence (max 5 MB)</label>
                        <input
                          type="file"
                          accept=".jpg,.jpeg,.png,.webp,.pdf"
                          onChange={(e) => setIncidentFile(e.target.files?.[0] || null)}
                          className="text-slate-300"
                        />
                      </div>

                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => setShowIncidentForm(false)}
                          className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300 hover:bg-slate-800"
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          disabled={busyAction}
                          className="rounded-lg bg-rose-600 px-4 py-1.5 font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
                        >
                          Submit Incident Report
                        </button>
                      </div>
                    </form>
                  )}
                </div>

                <LiveTrackingPanel
                  shipment={selected}
                  canShareGps={true}
                  onShipmentUpdated={loadAssigned}
                />

                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <FileWarning className="h-4 w-4 text-amber-400" />
                    My Reported Incidents ({myReports.length})
                  </h3>
                  {myReports.length === 0 ? (
                    <p className="text-xs text-slate-400">You have not submitted any incident reports yet.</p>
                  ) : (
                    <div className="space-y-2">
                      {myReports.map((r) => (
                        <div key={r.id} className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <p className="font-semibold text-white">
                              {r.disruption_code} · {r.title}
                              {r.is_synthetic && (
                                <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                                  SIMULATED
                                </span>
                              )}
                            </p>
                            <p className="text-slate-400">
                              {r.disruption_type} · {r.severity_level} · {r.affected_location} · {new Date(r.occurred_at).toLocaleString()}
                            </p>
                          </div>
                          <span className="rounded-full border border-blue-500/40 bg-blue-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-blue-200">
                            {r.lifecycle_status}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
