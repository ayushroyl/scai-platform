import { RefreshCw } from 'lucide-react';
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
  const [isMock, setIsMock] = useState(true);
  const [state, setState] = useState({
    shipments: [],
    inventory: [],
    suppliers: [],
    disruptions: [],
    recommendations: [],
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    const [shp, inv, sup, dis, rec] = await Promise.all([
      getShipments(),
      getInventory(),
      getSuppliers(),
      getDisruptions(),
      getRecommendations(),
    ]);
    setState({
      shipments: shp.data,
      inventory: inv.data,
      suppliers: sup.data,
      disruptions: dis.data,
      recommendations: rec.data,
    });
    setIsMock(shp.isMock || inv.isMock || sup.isMock || dis.isMock || rec.isMock);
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
      {loading ? (
        <Loading message="Aggregating supply chain metrics..." />
      ) : (
        <ExecutiveDashboardView {...state} isMock={isMock} />
      )}
    </div>
  );
}
