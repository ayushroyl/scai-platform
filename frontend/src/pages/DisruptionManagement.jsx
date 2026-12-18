import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Eye,
  MapPin,
  RefreshCw,
  Search,
  ShieldAlert,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { MapContainer, Marker, Popup, TileLayer } from 'react-leaflet';
import CalamityRecoveryPanel from '../components/CalamityRecoveryPanel';
import DataTable from '../components/DataTable';
import Header from '../components/Header';
import Loading from '../components/Loading';
import Modal from '../components/Modal';
import StatusBadge from '../components/StatusBadge';
import api from '../services/api';
import {
  getDisruptionDetail,
  getScopedDisruptions,
  updateIncidentStatus,
} from '../services/disruptionService';
import { subscribeRealtimeEvents } from '../services/websocketService';

export default function DisruptionManagement() {
  const [disruptions, setDisruptions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [banner, setBanner] = useState('');
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState('All');
  const [statusFilter, setStatusFilter] = useState('All');
  const [categoryFilter, setCategoryFilter] = useState('All');
  const [dateFrom, setDateFrom] = useState('');
  const [selected, setSelected] = useState(null);
  const [resolutionNotes, setResolutionNotes] = useState('');
  const [busyStatus, setBusyStatus] = useState(false);

  const loadDisruptions = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = {};
      if (severityFilter !== 'All') params.severity = severityFilter.toUpperCase();
      if (statusFilter !== 'All') params.status = statusFilter;
      if (categoryFilter !== 'All') params.category = categoryFilter;
      if (search.trim()) params.search = search.trim();
      if (dateFrom) params.date_from = new Date(`${dateFrom}T00:00:00Z`).toISOString();
      const rows = await getScopedDisruptions(params);
      setDisruptions(rows);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load warehouse-scoped incidents.');
      setDisruptions([]);
    } finally {
      setLoading(false);
    }
  }, [severityFilter, statusFilter, categoryFilter, search, dateFrom]);

  useEffect(() => {
    loadDisruptions();
  }, [loadDisruptions]);

  useEffect(() => {
    return subscribeRealtimeEvents((ev) => {
      if (
        ev.event === 'DISRUPTION_REPORTED' ||
        ev.event === 'DISRUPTION_ACKNOWLEDGED' ||
        ev.event === 'DISRUPTION_STATUS_UPDATED' ||
        ev.event === 'resync'
      ) {
        if (ev.event === 'DISRUPTION_REPORTED') {
          setBanner(
            `New driver incident reported${ev.tracking_id ? ` for ${ev.tracking_id}` : ''} (${ev.severity_level || 'MEDIUM'}).`
          );
        }
        loadDisruptions();
      }
    });
  }, [loadDisruptions]);

  const openDetail = async (row) => {
    try {
      const detail = await getDisruptionDetail(row.id);
      setSelected(detail);
      setResolutionNotes(detail.resolution_notes || '');
    } catch {
      setSelected(row);
      setResolutionNotes(row.resolution_notes || '');
    }
  };

  async function handleStatusUpdate(id, newStatus) {
    setBusyStatus(true);
    setError('');
    try {
      const updated = await updateIncidentStatus(id, newStatus, resolutionNotes);
      setSelected(updated);
      setBanner(`Incident ${updated.disruption_code} transitioned to ${updated.lifecycle_status}.`);
      await loadDisruptions();
    } catch (err) {
      setError(err?.response?.data?.detail || `Failed to update status to ${newStatus}.`);
    } finally {
      setBusyStatus(false);
    }
  }

  async function handleDownloadEvidence(incidentId, filename) {
    try {
      const res = await api.get(`/disruptions/${incidentId}/evidence`, {
        responseType: 'blob',
      });
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename || `incident-${incidentId}-evidence`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to download incident evidence.');
    }
  }

  const categories = useMemo(() => {
    const unique = Array.from(new Set(disruptions.map((d) => d.disruption_type).filter(Boolean)));
    return ['All', ...unique];
  }, [disruptions]);

  const columns = [
    {
      key: 'disruption_code',
      label: 'Incident',
      sortable: true,
      render: (row) => (
        <div>
          <p className="font-semibold text-white flex items-center gap-1.5">
            {row.disruption_type}
            {row.is_synthetic && (
              <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                SIMULATED
              </span>
            )}
          </p>
          <p className="text-xs text-slate-400">
            {row.disruption_code} · {row.title}
          </p>
        </div>
      ),
    },
    {
      key: 'shipment_tracking_id',
      label: 'Shipment / Driver',
      sortable: true,
      render: (row) => (
        <div>
          <p className="font-mono text-xs text-blue-300">
            {row.shipment_tracking_id || (row.shipment_id ? `#${row.shipment_id}` : 'N/A')}
          </p>
          <p className="text-[11px] text-slate-400">
            {row.reporting_driver ? `Driver: ${row.reporting_driver}` : row.source}
          </p>
        </div>
      ),
    },
    {
      key: 'severity_level',
      label: 'Severity',
      sortable: true,
      render: (row) => <StatusBadge status={row.severity_level} />,
    },
    {
      key: 'affected_location',
      label: 'Location',
      render: (row) => (
        <span className="inline-flex items-center gap-1 text-slate-300 text-xs">
          <MapPin className="h-3.5 w-3.5 text-slate-500" />
          {row.affected_location || 'Unknown'}
        </span>
      ),
    },
    {
      key: 'lifecycle_status',
      label: 'Lifecycle',
      sortable: true,
      render: (row) => <StatusBadge status={row.lifecycle_status} />,
    },
    {
      key: 'actions',
      label: 'Actions',
      render: (row) => (
        <button
          type="button"
          onClick={() => openDetail(row)}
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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Header
          title="Disruption Management"
          subtitle="Monitor warehouse-scoped driver incident reports, severity assessments, and lifecycle audit trails."
        />
        <button
          type="button"
          onClick={loadDisruptions}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Incidents
        </button>
      </div>

      {banner && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-950/40 px-4 py-3 text-xs text-amber-200 flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-amber-400 shrink-0" />
          <span>{banner}</span>
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <CalamityRecoveryPanel />

      <div className="scai-card flex flex-col gap-3 p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="relative flex-1 max-w-md">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search shipment ID, incident code, title, or location..."
              className="scai-input pl-9"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {['All', 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((sev) => (
              <button
                key={sev}
                type="button"
                onClick={() => setSeverityFilter(sev)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  severityFilter === sev
                    ? 'bg-blue-600 text-white'
                    : 'bg-[#081020] text-slate-400 border border-slate-800 hover:text-slate-200'
                }`}
              >
                {sev}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#081020] px-2.5 py-1.5 text-slate-200"
          >
            <option value="All">All Statuses</option>
            {['SUBMITTED', 'ACKNOWLEDGED', 'INVESTIGATING', 'REPORTED', 'VERIFIED', 'RESOLVED', 'CLOSED', 'REJECTED'].map((st) => (
              <option key={st} value={st}>{st}</option>
            ))}
          </select>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#081020] px-2.5 py-1.5 text-slate-200"
          >
            {categories.map((c) => (
              <option key={c} value={c}>{c === 'All' ? 'All Categories' : c}</option>
            ))}
          </select>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#081020] px-2.5 py-1.5 text-slate-200"
          />
        </div>
      </div>

      {loading ? (
        <Loading message="Loading warehouse-scoped disruptions..." />
      ) : (
        <DataTable
          columns={columns}
          data={disruptions}
          onRowClick={openDetail}
        />
      )}

      <Modal
        isOpen={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={`Incident Details — ${selected?.disruption_code || ''}`}
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <div className="flex items-start justify-between gap-3 rounded-lg border border-slate-800 bg-[#081020] p-3.5">
              <div className="flex items-start gap-2.5">
                <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400 mt-0.5" />
                <div>
                  <p className="font-semibold text-white">
                    {selected.title} ({selected.disruption_type})
                  </p>
                  <p className="text-xs text-slate-400">
                    Shipment {selected.shipment_tracking_id || `#${selected.shipment_id || 'N/A'}`} · Driver: {selected.reporting_driver || 'Operator'} · {selected.affected_location}
                  </p>
                  <p className="text-[11px] text-slate-400 mt-1">
                    Source: <strong>{selected.is_synthetic ? 'SIMULATED' : 'OPERATIONAL'}</strong> · Verification: <strong>{selected.verification_status}</strong> · Cargo Affected: <strong>{selected.cargo_affected ? `Yes (${selected.reported_affected_qty} units)` : 'No'}</strong> · Can Continue: <strong>{selected.can_continue ? 'Yes' : 'No'}</strong>
                  </p>
                </div>
              </div>
              <StatusBadge status={selected.severity_level} />
            </div>

            {selected.description && (
              <div className="rounded-lg border border-slate-800 bg-[#081020] p-3 text-xs text-slate-200">
                {selected.description}
              </div>
            )}

            {typeof selected.latitude === 'number' && typeof selected.longitude === 'number' && (
              <div className="h-44 overflow-hidden rounded-lg border border-slate-800">
                <MapContainer
                  center={[selected.latitude, selected.longitude]}
                  zoom={10}
                  className="h-full w-full"
                >
                  <TileLayer
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                    attribution="&copy; OpenStreetMap contributors"
                  />
                  <Marker position={[selected.latitude, selected.longitude]}>
                    <Popup>
                      {selected.disruption_code} — {selected.affected_location}
                    </Popup>
                  </Marker>
                </MapContainer>
              </div>
            )}

            {selected.evidence_storage_key || selected.evidence_filename ? (
              <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#081020] p-3 text-xs">
                <span className="text-slate-300">
                  Evidence: <strong>{selected.evidence_filename || 'Attached file'}</strong> ({selected.evidence_mime_type})
                </span>
                <button
                  type="button"
                  onClick={() => handleDownloadEvidence(selected.id, selected.evidence_filename)}
                  className="inline-flex items-center gap-1 rounded bg-blue-600/20 px-2.5 py-1 text-blue-300 hover:bg-blue-600/35"
                >
                  <Download className="h-3.5 w-3.5" /> Download Evidence
                </button>
              </div>
            ) : null}

            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Status / Investigation Explanation Notes
              </label>
              <textarea
                rows={2}
                value={resolutionNotes}
                onChange={(e) => setResolutionNotes(e.target.value)}
                placeholder="Document acknowledgement, investigation findings, or resolution notes..."
                className="scai-input"
              />
            </div>

            {Array.isArray(selected.audit_history) && selected.audit_history.length > 0 && (
              <div className="rounded-lg border border-slate-800 bg-[#081020] p-3 text-xs space-y-1.5 max-h-32 overflow-y-auto">
                <p className="font-semibold text-slate-300">Audit Trail</p>
                {selected.audit_history.map((log) => (
                  <p key={log.id} className="text-slate-400">
                    {log.previous_status || 'NEW'} → <strong className="text-white">{log.new_status}</strong> · {new Date(log.created_at).toLocaleString()} {log.notes ? `— ${log.notes}` : ''}
                  </p>
                ))}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
              <StatusBadge status={selected.lifecycle_status} />
              <div className="flex flex-wrap gap-2">
                {['SUBMITTED', 'REPORTED'].includes(selected.lifecycle_status) && (
                  <button
                    type="button"
                    disabled={busyStatus}
                    onClick={() => handleStatusUpdate(selected.id, 'ACKNOWLEDGED')}
                    className="scai-btn-secondary text-xs"
                  >
                    Acknowledge
                  </button>
                )}
                {['SUBMITTED', 'REPORTED', 'ACKNOWLEDGED'].includes(selected.lifecycle_status) && (
                  <button
                    type="button"
                    disabled={busyStatus}
                    onClick={() => handleStatusUpdate(selected.id, 'INVESTIGATING')}
                    className="scai-btn-secondary text-xs"
                  >
                    Investigate
                  </button>
                )}
                {!['RESOLVED', 'CLOSED', 'REJECTED'].includes(selected.lifecycle_status) && (
                  <button
                    type="button"
                    disabled={busyStatus}
                    onClick={() => handleStatusUpdate(selected.id, 'RESOLVED')}
                    className="scai-btn-primary text-xs"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    Resolve
                  </button>
                )}
                {['INVESTIGATING', 'RESOLVED'].includes(selected.lifecycle_status) && (
                  <button
                    type="button"
                    disabled={busyStatus}
                    onClick={() => handleStatusUpdate(selected.id, 'CLOSED')}
                    className="scai-btn-secondary text-xs"
                  >
                    Close
                  </button>
                )}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
