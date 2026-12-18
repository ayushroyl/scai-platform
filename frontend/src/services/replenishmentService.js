import api from './api';

export async function getReplenishmentOverview() {
  const { data } = await api.get('/replenishment/overview');
  return data;
}

export async function getReplenishmentAnalysis(params = {}) {
  const { data } = await api.get('/replenishment/analysis', { params });
  return data;
}

export async function generateReplenishmentRecommendation(payload) {
  const { data } = await api.post('/replenishment/recommendations', payload);
  return data;
}

export async function getReplenishmentRecommendations(params = {}) {
  const { data } = await api.get('/replenishment/recommendations', { params });
  return data;
}

export async function approveReplenishmentRecommendation(recId, payload = {}) {
  const { data } = await api.post(`/replenishment/recommendations/${recId}/approve`, payload);
  return data;
}

export async function rejectReplenishmentRecommendation(recId, reason = '') {
  const { data } = await api.post(`/replenishment/recommendations/${recId}/reject`, { reason });
  return data;
}

export async function getPurchaseOrders(params = {}) {
  const { data } = await api.get('/purchase-orders', { params });
  return data;
}

export async function receivePurchaseOrder(poId, payload) {
  const { data } = await api.post(`/purchase-orders/${poId}/receive`, payload);
  return data;
}

export async function runReplenishmentMonitor() {
  const { data } = await api.post('/replenishment/monitor');
  return data;
}
