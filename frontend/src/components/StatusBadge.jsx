const VARIANT_STYLES = {
  // Shipments
  'In Transit': 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  Delivered: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  Delayed: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  Pending: 'bg-amber-500/15 text-amber-300 border-amber-500/30',

  // Inventory
  'In Stock': 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  'Low Stock': 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  'Out of Stock': 'bg-rose-500/15 text-rose-300 border-rose-500/30',

  // Agents
  Active: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  Processing: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  Idle: 'bg-slate-500/20 text-slate-300 border-slate-500/30',
  Failed: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  Success: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',

  // Risk & Severity
  Low: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  Medium: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  High: 'bg-orange-500/15 text-orange-300 border-orange-500/30',
  Critical: 'bg-rose-500/15 text-rose-300 border-rose-500/30',

  // Disruptions & Recommendations
  Investigating: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  Resolved: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  Approved: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  Rejected: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
};

export default function StatusBadge({ status, className = '' }) {
  const style =
    VARIANT_STYLES[status] ||
    'bg-slate-700/40 text-slate-300 border-slate-600/40';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${style} ${className}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {status}
    </span>
  );
}
