import { AlertTriangle, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import Header from '../components/Header';
import Loading from '../components/Loading';
import ExecutiveDashboardView from '../dashboards/ExecutiveDashboard';
import { getDisruptions } from '../services/disruptionService';
import { getInventory } from '../services/inventoryService';
import { getRecommendations } from '../services/recommendationService';
import { getShipments } from '../services/shipmentService';
import { getSuppliers } from '../services/supplierService';

export default function ExecutiveDashboard() {
  const [loading, setLoading] = useState(true);
  const [isMock, setIsMock] = useState(false);
  const [errors, setErrors] = useState([]);
  const [state, setState] = useState({
    shipments: [],
    inventory: [],
    suppliers: [],
    disruptions: [],
    recommendations: [],
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    setErrors([]);
    const labels = ['Shipments', 'Inventory', 'Suppliers', 'Disruptions', 'Recommendations'];
    const results = await Promise.allSettled([
      getShipments(),
      getInventory(),
      getSuppliers(),
      getDisruptions(),
      getRecommendations(),
    ]);

    const nextErrors = [];
    const pick = (res, idx, fallback = []) => {
      if (res.status === 'fulfilled') return res.value;
      const err = res.reason;
      nextErrors.push(`${labels[idx]}: ${err?.message || 'API request failed'}`);
      return { data: fallback, isMock: false };
    };

    const shp = pick(results[0], 0);
    const inv = pick(results[1], 1);
    const sup = pick(results[2], 2);
    const dis = pick(results[3], 3);
    const rec = pick(results[4], 4);

    setState({
      shipments: shp.data || [],
      inventory: inv.data || [],
      suppliers: sup.data || [],
      disruptions: dis.data || [],
      recommendations: rec.data || [],
    });
    setIsMock(Boolean(shp.isMock || inv.isMock || sup.isMock || dis.isMock || rec.isMock));
    setErrors(nextErrors);
    setLoading(false);
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  return (
    <div>
      <Header
        title="Executive Control Tower"
        subtitle="Real-time operational overview across shipments, inventory, suppliers, and AI recommendations."
        isMock={isMock}
        actions={
          <button
            type="button"
            onClick={loadAll}
            disabled={loading}
            className="scai-btn-secondary"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh Telemetry
          </button>
        }
      />
      {errors.length > 0 && (
        <div className="mb-4 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200 space-y-1">
          <div className="flex items-center gap-2 font-semibold text-rose-300">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>Some live backend endpoints reported errors:</span>
          </div>
          {errors.map((msg, i) => (
            <p key={i} className="pl-6 text-rose-200/90">• {msg}</p>
          ))}
        </div>
      )}
      {loading ? (
        <Loading message="Aggregating supply chain metrics..." />
      ) : (
        <ExecutiveDashboardView {...state} isMock={isMock} />
      )}
    </div>
  );
}
