import api from './api';

export async function getProductsCatalog() {
  const { data } = await api.get('/products');
  return data;
}

export async function getInventoryAvailability(params = {}) {
  const { data } = await api.get('/inventory/availability', { params });
  return data;
}

export async function placeOrder(payload) {
  const { data } = await api.post('/orders', payload);
  return data;
}

export async function getMyOrders(params = {}) {
  const { data } = await api.get('/orders/my-orders', { params });
  return data;
}

export async function getAllOrders(params = {}) {
  const { data } = await api.get('/orders', { params });
  return data;
}

export async function getOrderDetail(orderId) {
  const { data } = await api.get(`/orders/${orderId}`);
  return data;
}

export async function cancelOrder(orderId, reason = '') {
  const { data } = await api.post(`/orders/${orderId}/cancel`, { reason });
  return data;
}

export async function updateOrderStatus(orderId, status) {
  const { data } = await api.patch(`/orders/${orderId}/status`, { status });
  return data;
}

export async function getOrderFulfilmentSummary(orderId) {
  const { data } = await api.get(`/orders/${orderId}/fulfilment-summary`);
  return data;
}

export async function confirmOrderDelivery(orderId, payload) {
  const { data } = await api.post(`/orders/${orderId}/confirm-delivery`, payload);
  return data;
}
