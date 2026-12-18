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

  // Customer Orders (Phase 3)
  PENDING: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  CONFIRMED: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  FULLY_ALLOCATED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  PARTIALLY_ALLOCATED: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  BACKORDERED: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  DISPATCHED: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  DELIVERED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  CANCELLED: 'bg-slate-500/20 text-slate-300 border-slate-500/30',

  // Partner Distributors & Backup Sourcing (Phase 4)
  ACTIVE: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  PENDING_VERIFICATION: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  SUSPENDED: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  INACTIVE: 'bg-slate-500/20 text-slate-300 border-slate-500/30',
  PENDING_APPROVAL: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  SENT_TO_DISTRIBUTOR: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  RESERVED: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  REJECTED: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  EXPIRED: 'bg-slate-500/20 text-slate-400 border-slate-600/30',

  // Replenishment & POs (Phase 5)
  GENERATED: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  PENDING_REVIEW: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  APPROVED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  PURCHASE_ORDER_CREATED: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  PARTIALLY_RECEIVED: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  RECEIVED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',

  // Phase 6 Calamities & Recovery
  REPORTED: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  VERIFIED: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  ANALYSING: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  AWAITING_APPROVAL: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  RECOVERY_APPROVED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  RECOVERY_IN_PROGRESS: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  RESOLVED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  COMPLETED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  PARTIAL: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  CRITICAL: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  HIGH: 'bg-orange-500/15 text-orange-300 border-orange-500/30',
  MEDIUM: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  LOW: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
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
