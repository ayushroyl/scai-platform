import api, { executeWithFallback } from './api';
import { MOCK_SUPPLIERS } from './mockData';

export async function getSuppliers() {
  return executeWithFallback(
    () => api.get('/suppliers'),
    () => [...MOCK_SUPPLIERS]
  );
}
