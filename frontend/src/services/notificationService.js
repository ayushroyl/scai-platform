import api from './api';

export async function listNotifications(params = {}) {
  const { data } = await api.get('/notifications', { params });
  return data;
}

export async function getUnreadCount() {
  const { data } = await api.get('/notifications/unread-count');
  return data;
}

export async function markNotificationRead(id) {
  const { data } = await api.patch(`/notifications/${id}/read`);
  return data;
}

export async function markAllNotificationsRead() {
  const { data } = await api.patch('/notifications/read-all');
  return data;
}

export async function getNotificationPreferences() {
  const { data } = await api.get('/notifications/preferences');
  return data;
}

export async function updateNotificationPreferences(payload) {
  const { data } = await api.patch('/notifications/preferences', payload);
  return data;
}

export async function listOperationalNotifications(params = {}) {
  const { data } = await api.get('/notifications/operations', { params });
  return data;
}

export async function getDeliveryStatusSummary() {
  const { data } = await api.get('/notifications/delivery-status');
  return data;
}

export async function retryNotificationDelivery(id) {
  const { data } = await api.post(`/notifications/${id}/retry`);
  return data;
}
