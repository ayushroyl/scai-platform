import api from './api';

export async function getReconciliationOverview() {
  const { data } = await api.get('/reconciliation/overview');
  return data;
}

export async function getReconciliationMetrics() {
  const { data } = await api.get('/reconciliation/metrics');
  return data;
}

export async function listManifests(params = {}) {
  const { data } = await api.get('/reconciliation/manifests', { params });
  return data;
}

export async function getManifest(manifestId) {
  const { data } = await api.get(`/reconciliation/manifests/${manifestId}`);
  return data;
}

export async function createManifest(payload) {
  const { data } = await api.post('/reconciliation/manifests', payload);
  return data;
}

export async function recordGoodsReceipt(payload) {
  const { data } = await api.post('/reconciliation/receipts', payload);
  return data;
}

export async function reverseGoodsReceipt(receiptId, reason) {
  const { data } = await api.post(`/reconciliation/receipts/${receiptId}/reverse`, {
    reason,
  });
  return data;
}

export async function listReconciliationRecords(params = {}) {
  const { data } = await api.get('/reconciliation/records', { params });
  return data;
}

export async function getReconciliationRecord(reconId) {
  const { data } = await api.get(`/reconciliation/records/${reconId}`);
  return data;
}

export async function investigateDiscrepancy(reconId, payload) {
  const { data } = await api.patch(
    `/reconciliation/records/${reconId}/investigate`,
    payload
  );
  return data;
}
