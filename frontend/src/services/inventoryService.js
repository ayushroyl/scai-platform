import api, { executeWithFallback } from './api';
import { MOCK_INVENTORY } from './mockData';

let mockStore = [...MOCK_INVENTORY];

function deriveStockStatus(stock, reorderPoint) {
  if (Number(stock) <= 0) return 'Out of Stock';
  if (Number(stock) <= Number(reorderPoint)) return 'Low Stock';
  return 'In Stock';
}

export async function getInventory() {
  return executeWithFallback(
    () => api.get('/inventory'),
    () => [...mockStore]
  );
}

export async function addInventoryItem(payload) {
  const stock = Number(payload.stock);
  const reorderPoint = Number(payload.reorderPoint);
  const newItem = {
    id: `INV-${Math.floor(110 + Math.random() * 800)}`,
    sku: payload.sku,
    name: payload.name,
    category: payload.category || 'Components',
    warehouse: payload.warehouse,
    stock,
    reorderPoint,
    unitCost: Number(payload.unitCost || 0),
    status: deriveStockStatus(stock, reorderPoint),
  };

  return executeWithFallback(
    () => api.post('/inventory', newItem),
    () => {
      mockStore = [newItem, ...mockStore];
      return newItem;
    }
  );
}

export async function updateInventoryItem(id, updates) {
  return executeWithFallback(
    () => api.put(`/inventory/${id}`, updates),
    () => {
      mockStore = mockStore.map((item) => {
        if (item.id !== id) return item;
        const stock = updates.stock !== undefined ? Number(updates.stock) : item.stock;
        const reorderPoint =
          updates.reorderPoint !== undefined ? Number(updates.reorderPoint) : item.reorderPoint;
        return {
          ...item,
          ...updates,
          stock,
          reorderPoint,
          status: deriveStockStatus(stock, reorderPoint),
        };
      });
      return mockStore.find((item) => item.id === id);
    }
  );
}
