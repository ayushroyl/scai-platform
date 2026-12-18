import api from './api';

export async function getDistributors(params = {}) {
  const { data } = await api.get('/distributors', { params });
  return data;
}

export async function registerDistributor(payload) {
  const { data } = await api.post('/distributors', payload);
  return data;
}

export async function updateDistributor(distributorId, payload) {
  const { data } = await api.patch(`/distributors/${distributorId}`, payload);
  return data;
}

export async function getDistributorInventory(distributorId) {
  const { data } = await api.get(`/distributors/${distributorId}/inventory`);
  return data;
}

export async function upsertDistributorInventory(distributorId, payload) {
  const { data } = await api.put(`/distributors/${distributorId}/inventory`, payload);
  return data;
}

export async function discoverBackupDistributors(payload) {
  const { data } = await api.post('/sourcing/recommendations', payload);
  return data;
}

export async function createSourcingRequest(payload) {
  const { data } = await api.post('/sourcing-requests', payload);
  return data;
}

export async function getSourcingRequests(params = {}) {
  const { data } = await api.get('/sourcing-requests', { params });
  return data;
}

export async function approveSourcingRequest(requestId) {
  const { data } = await api.post(`/sourcing-requests/${requestId}/approve`);
  return data;
}

export async function rejectSourcingRequest(requestId, reason = '') {
  const { data } = await api.post(`/sourcing-requests/${requestId}/reject`, { reason });
  return data;
}

export async function cancelSourcingRequest(requestId, reason = '') {
  const { data } = await api.post(`/sourcing-requests/${requestId}/cancel`, { reason });
  return data;
}

// Distributor self-service
export async function getMyDistributorProfile() {
  const { data } = await api.get('/distributor/me');
  return data;
}

export async function getMyDistributorInventory() {
  const { data } = await api.get('/distributor/me/inventory');
  return data;
}

export async function updateMyDistributorInventory(payload) {
  const { data } = await api.put('/distributor/me/inventory', payload);
  return data;
}

export async function getMyDistributorRequests() {
  const { data } = await api.get('/distributor/me/sourcing-requests');
  return data;
}

export async function acceptMySourcingRequest(requestId, payload = {}) {
  const { data } = await api.post(`/distributor/me/sourcing-requests/${requestId}/accept`, payload);
  return data;
}

export async function rejectMySourcingRequest(requestId, reason = '') {
  const { data } = await api.post(`/distributor/me/sourcing-requests/${requestId}/reject`, { reason });
  return data;
}
