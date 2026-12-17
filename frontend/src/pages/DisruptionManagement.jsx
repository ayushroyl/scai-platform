import { AlertTriangle, CheckCircle2, Eye, MapPin, Search } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import DataTable from '../components/DataTable';
import Header from '../components/Header';
import Loading from '../components/Loading';
import Modal from '../components/Modal';
import StatusBadge from '../components/StatusBadge';
import {
  getDisruptions,
  updateDisruptionStatus,
} from '../services/disruptionService';

export default function DisruptionManagement() {
  const [disruptions, setDisruptions] = useState([]);
  const [isMock, setIsMock] = useState(true);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState('All');
  const [selected, setSelected] = useState(null);
  const [resolutionNotes, setResolutionNotes] = useState('');

  const loadDisruptions = useCallback(async () => {
    setLoading(true);
    const res = await getDisruptions();
    setDisruptions(res.data);
    setIsMock(res.isMock);
    setLoading(false);
  }, []);

  useEffect(() => {
    loadDisruptions();
  }, [loadDisruptions]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return disruptions.filter((d) => {
      const matchSev = severityFilter === 'All' || d.severity === severityFilter;
      const matchQ =
        !q ||
        d.type.toLowerCase().includes(q) ||
        d.affectedShipment.toLowerCase().includes(q) ||
        d.location.toLowerCase().includes(q);
      return matchSev && matchQ;
    });
  }, [disruptions, search, severityFilter]);

  async function handleStatusUpdate(id, newStatus) {
    const res = await updateDisruptionStatus(id, newStatus, resolutionNotes);
    setDisruptions((prev) =>
      prev.map((d) => (d.id === id ? { ...d, ...res.data } : d))
    );
    if (selected?.id === id) {
      setSelected((prev) => ({ ...prev, ...res.data }));
    }
    if (newStatus === 'Resolved') {
      setResolutionNotes('');
    }
  }

  const columns = [
    {
      key: 'id',
      label: 'Disruption',
      sortable: true,
      render: (row) => (
        <div>
          <p className="font-semibold text-white">{row.type}</p>
          <p className="text-xs text-slate-400">{row.id}</p>
        </div>
      ),
    },
    {
      key: 'affectedShipment',
      label: 'Affected Shipment',
      sortable: true,
      render: (row) => (
        <span className="font-mono text-xs text-blue-300">
          {row.affectedShipment}
        </span>
      ),
    },
    {
      key: 'severity',
      label: 'Severity',
      sortable: true,
      render: (row) => <StatusBadge status={row.severity} />,
    },
    {
      key: 'location',
      label: 'Location',
      render: (row) => (
        <span className="inline-flex items-center gap-1 text-slate-300">
          <MapPin className="h-3.5 w-3.5 text-slate-500" />
          {row.location}
        </span>
      ),
    },
    { key: 'estimatedImpact', label: 'Estimated Impact' },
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
          onClick={() => {
            setSelected(row);
            setResolutionNotes(row.resolutionNotes || '');
          }}
          className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-[#0d1930] px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"
        >
          <Eye className="h-3.5 w-3.5" />
          Resolve
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <Header
        title="Disruption Management"
        subtitle="Monitor supply chain disruptions, severity assessments, and execute mitigation resolutions."
        isMock={isMock}
      />

      <div className="scai-card flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search type, shipment ID, or location..."
            className="scai-input pl-9"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {['All', 'Critical', 'High', 'Medium', 'Low'].map((sev) => (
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

      {loading ? (
        <Loading message="Loading active disruptions..." />
      ) : (
        <DataTable
          columns={columns}
          data={filtered}
          onRowClick={(row) => {
            setSelected(row);
            setResolutionNotes(row.resolutionNotes || '');
          }}
        />
      )}

      <Modal
        isOpen={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={`Disruption Resolution — ${selected?.id || ''}`}
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <div className="flex items-start justify-between gap-3 rounded-lg border border-slate-800 bg-[#081020] p-3.5">
              <div className="flex items-start gap-2.5">
                <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400 mt-0.5" />
                <div>
                  <p className="font-semibold text-white">{selected.type}</p>
                  <p className="text-xs text-slate-400">
                    Shipment {selected.affectedShipment} • {selected.location}
                  </p>
                </div>
              </div>
              <StatusBadge status={selected.severity} />
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#081020] p-3.5 text-xs space-y-2">
              <div>
                <p className="text-slate-400">Estimated Impact</p>
                <p className="font-medium text-rose-300 mt-0.5">
                  {selected.estimatedImpact}
                </p>
              </div>
              <div>
                <p className="text-slate-400">Suggested Mitigation</p>
                <p className="text-slate-200 mt-0.5">{selected.suggestedMitigation}</p>
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Resolution Notes
              </label>
              <textarea
                rows={3}
                value={resolutionNotes}
                onChange={(e) => setResolutionNotes(e.target.value)}
                placeholder="Document mitigation actions taken..."
                className="scai-input"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
              <StatusBadge status={selected.status} />
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => handleStatusUpdate(selected.id, 'Investigating')}
                  className="scai-btn-secondary text-xs"
                >
                  Mark Investigating
                </button>
                <button
                  type="button"
                  onClick={() => handleStatusUpdate(selected.id, 'Resolved')}
                  className="scai-btn-primary text-xs"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  Mark Resolved
                </button>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
