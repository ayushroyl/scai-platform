export default function StatCard({
  title,
  value,
  subtitle,
  icon: Icon,
  trend,
  accent = 'blue',
}) {
  const accentMap = {
    blue: 'from-blue-500/20 to-indigo-500/5 text-blue-400 border-blue-500/20',
    emerald: 'from-emerald-500/20 to-teal-500/5 text-emerald-400 border-emerald-500/20',
    amber: 'from-amber-500/20 to-orange-500/5 text-amber-400 border-amber-500/20',
    rose: 'from-rose-500/20 to-red-500/5 text-rose-400 border-rose-500/20',
    cyan: 'from-cyan-500/20 to-blue-500/5 text-cyan-400 border-cyan-500/20',
  };

  return (
    <div className="scai-card p-5 hover:border-slate-700 transition-colors">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
            {title}
          </p>
          <p className="mt-2 text-2xl font-bold text-white tracking-tight">
            {value}
          </p>
        </div>
        {Icon && (
          <div
            className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border bg-gradient-to-br ${
              accentMap[accent] || accentMap.blue
            }`}
          >
            <Icon className="h-5 w-5" />
          </div>
        )}
      </div>
      {(subtitle || trend) && (
        <div className="mt-3 flex items-center justify-between text-xs">
          <span className="text-slate-400">{subtitle}</span>
          {trend && <span className="font-medium text-blue-300">{trend}</span>}
        </div>
      )}
    </div>
  );
}
