import api, { executeWithFallback } from './api';
import { MOCK_SHIPMENTS } from './mockData';

let mockStore = [...MOCK_SHIPMENTS];

export async function getShipments() {
  return executeWithFallback(
    () => api.get('/shipments'),
    () => [...mockStore]
  );
}

export async function createShipment(payload) {
  const newItem = {
    id: `SHP-${Math.floor(9050 + Math.random() * 900)}`,
    origin: payload.origin,
    destination: payload.destination,
    transportAgent: payload.transportAgent,
    status: payload.status || 'Pending',
    expectedDelivery: payload.expectedDelivery,
    delayHours: payload.status === 'Delayed' ? 6 : 0,
    delayed: payload.status === 'Delayed',
    cargo: payload.cargo || 'Standard Supply Freight',
    carrierMode: payload.carrierMode || 'Ocean Freight',
    progress: payload.status === 'Delivered' ? 100 : payload.status === 'Pending' ? 10 : 45,
  };

  return executeWithFallback(
    () => api.post('/shipments', payload),
    () => {
      mockStore = [newItem, ...mockStore];
      return newItem;
    }
  );
}

export async function updateShipmentStatus(id, status) {
  return executeWithFallback(
    () => api.patch(`/shipments/${id}/status`, { status }),
    () => {
      mockStore = mockStore.map((s) =>
        s.id === id
          ? {
              ...s,
              status,
              delayed: status === 'Delayed',
              delayHours: status === 'Delayed' ? Math.max(s.delayHours, 8) : 0,
              progress: status === 'Delivered' ? 100 : status === 'Pending' ? 15 : s.progress,
            }
          : s
      );
      return mockStore.find((s) => s.id === id);
    }
  );
}
