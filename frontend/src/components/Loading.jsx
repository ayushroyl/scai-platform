import { Loader2 } from 'lucide-react';

export default function Loading({ message = 'Loading data...' }) {
  return (
    <div className="flex flex-col items-center justify-center py-14 text-slate-400">
      <Loader2 className="h-8 w-8 animate-spin text-blue-400 mb-3" />
      <p className="text-sm font-medium">{message}</p>
    </div>
  );
}
