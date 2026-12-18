import api, { executeWithFallback } from './api';
import { MOCK_SHIPMENTS } from './mockData';

let mockStore = [...MOCK_SHIPMENTS];

const BACKEND_TO_UI_STATUS = {
  CREATED: 'Pending',
  DISPATCHED: 'In Transit',
  IN_TRANSIT: 'In Transit',
  OUT_FOR_DELIVERY: 'In Transit',
  ARRIVED: 'In Transit',
  DELIVERED: 'Delivered',
  DELAYED: 'Delayed',
  MISSING: 'Delayed',
  CANCELLED: 'Pending',
};

const UI_TO_BACKEND_STATUS = {
  Pending: 'CREATED',
  'In Transit': 'IN_TRANSIT',
  Delivered: 'DELIVERED',
  Delayed: 'DELAYED',
};

function extractCoords(obj, prefix) {
  const nested = obj?.[`${prefix}Coords`] || obj?.[`${prefix}_coords`];
  if (
    nested &&
    typeof nested.lat === 'number' &&
    typeof nested.lng === 'number' &&
    Number.isFinite(nested.lat) &&
    Number.isFinite(nested.lng)
  ) {
    return { lat: nested.lat, lng: nested.lng };
  }
  const lat = obj?.[`${prefix}_lat`] ?? obj?.[`${prefix}Lat`];
  const lng =
    obj?.[`${prefix}_lng`] ??
    obj?.[`${prefix}Lng`] ??
    obj?.[`${prefix}_lon`] ??
    obj?.[`${prefix}Lon`];
  if (
    typeof lat === 'number' &&
    typeof lng === 'number' &&
    Number.isFinite(lat) &&
    Number.isFinite(lng)
  ) {
    return { lat, lng };
  }
  return null;
}

export function normalizeShipment(raw) {
  if (!raw) return raw;
  const isBackendShape = Boolean(
    raw.tracking_id || raw.current_location !== undefined || raw.product_name
  );
  const rawStatus = raw.status || 'Pending';
  const uiStatus = BACKEND_TO_UI_STATUS[rawStatus] || rawStatus;

  const expectedIso = raw.expected_delivery || raw.expectedDelivery || '';
  const expectedDisplay = expectedIso ? String(expectedIso).slice(0, 10) : 'TBD';

  const currentLocation = raw.current_location ?? raw.currentLocation ?? '';
  const lastReportedAt =
    raw.updated_at || raw.lastReportedAt || raw.created_at || null;

  const originCoords =
    typeof raw.origin_lat === 'number' && typeof raw.origin_lng === 'number'
      ? { lat: raw.origin_lat, lng: raw.origin_lng }
      : extractCoords(raw, 'origin');
  const destinationCoords =
    typeof raw.destination_lat === 'number' && typeof raw.destination_lng === 'number'
      ? { lat: raw.destination_lat, lng: raw.destination_lng }
      : extractCoords(raw, 'destination');
  const currentCoords =
    typeof raw.last_gps_lat === 'number' && typeof raw.last_gps_lng === 'number'
      ? { lat: raw.last_gps_lat, lng: raw.last_gps_lng }
      : extractCoords(raw, 'current') ||
        (typeof raw.lat === 'number' && typeof raw.lng === 'number'
          ? { lat: raw.lat, lng: raw.lng }
          : null);

  return {
    ...raw,
    id: raw.tracking_id || raw.id,
    backendId: isBackendShape ? raw.id : undefined,
    origin: raw.origin || '',
    destination: raw.destination || '',
    currentLocation,
    lastReportedAt,
    hasLiveGps: Boolean(raw.has_live_gps ?? raw.hasLiveGps ?? false),
    originCoords,
    destinationCoords,
    currentCoords,
    transportAgent: raw.transport_agent || raw.transportAgent || 'Assigned Carrier',
    status: uiStatus,
    rawStatus,
    expectedDelivery: expectedDisplay,
    expectedDeliveryIso: expectedIso || null,
    delayed: Boolean(raw.delayed || uiStatus === 'Delayed' || rawStatus === 'MISSING'),
    delayHours: raw.delay_hours ?? raw.delayHours ?? (uiStatus === 'Delayed' ? 8 : 0),
    cargo: raw.product_name
      ? `${raw.product_name}${raw.quantity ? ` (${raw.quantity} units)` : ''}`
      : raw.cargo || 'Supply Freight',
    carrierMode: raw.carrier_mode || raw.carrierMode || 'Freight Corridor',
    progress:
      raw.progress ??
      (uiStatus === 'Delivered' ? 100 : uiStatus === 'Pending' ? 15 : 55),
  };
}

export async function getShipments() {
  const res = await executeWithFallback(
    () => api.get('/shipments'),
    () => [...mockStore]
  );
  const list = Array.isArray(res.data) ? res.data.map(normalizeShipment) : [];
  return { ...res, data: list };
}

export async function getShipmentHistory(id) {
  return executeWithFallback(
    () => api.get(`/shipments/${encodeURIComponent(id)}/history`),
    () => []
  );
}

export async function createShipment(payload) {
  const newItem = normalizeShipment({
    id: `SHP-${Math.floor(9050 + Math.random() * 900)}`,
    origin: payload.origin,
    destination: payload.destination,
    currentLocation: payload.currentLocation || payload.origin,
    lastReportedAt: new Date().toISOString().slice(0, 16).replace('T', ' ') + ' UTC',
    hasLiveGps: false,
    transportAgent: payload.transportAgent,
    status: payload.status || 'Pending',
    expectedDelivery: payload.expectedDelivery,
    delayHours: payload.status === 'Delayed' ? 6 : 0,
    delayed: payload.status === 'Delayed',
    cargo: payload.cargo || 'Standard Supply Freight',
    carrierMode: payload.carrierMode || 'Ocean Freight',
    progress: payload.status === 'Delivered' ? 100 : payload.status === 'Pending' ? 10 : 45,
  });

  const backendPayload = {
    product_name: payload.cargo?.trim() || 'Supply Chain Cargo',
    quantity: Number(payload.quantity) > 0 ? Number(payload.quantity) : 1,
    origin: payload.origin.trim(),
    destination: payload.destination.trim(),
    expected_delivery: payload.expectedDelivery
      ? new Date(payload.expectedDelivery).toISOString()
      : null,
    assigned_driver_id: payload.assignedDriverId ? Number(payload.assignedDriverId) : null,
  };

  const res = await executeWithFallback(
    () => api.post('/shipments', backendPayload),
    () => {
      mockStore = [newItem, ...mockStore];
      return newItem;
    }
  );
  return { ...res, data: normalizeShipment(res.data) };
}

export async function updateShipmentStatus(id, statusOrPayload, location = null, remarks = null) {
  const isObj = statusOrPayload && typeof statusOrPayload === 'object';
  const rawStatus = isObj ? statusOrPayload.status : statusOrPayload;
  const resolvedLocation = isObj ? statusOrPayload.location : location;
  const resolvedRemarks = isObj ? statusOrPayload.remarks : remarks;
  const backendStatus = UI_TO_BACKEND_STATUS[rawStatus] || rawStatus;
  const body = { status: backendStatus };
  if (resolvedLocation) body.location = resolvedLocation;
  if (resolvedRemarks) body.remarks = resolvedRemarks;

  const res = await executeWithFallback(
    () => api.patch(`/shipments/${encodeURIComponent(id)}/status`, body),
    () => {
      mockStore = mockStore.map((s) =>
        s.id === id
          ? {
              ...s,
              status: rawStatus,
              currentLocation:
                resolvedLocation ||
                (rawStatus === 'Delivered' ? s.destination : s.currentLocation),
              lastReportedAt: new Date().toISOString().slice(0, 16).replace('T', ' ') + ' UTC',
              delayed: rawStatus === 'Delayed',
              delayHours: rawStatus === 'Delayed' ? Math.max(s.delayHours || 0, 8) : 0,
              progress: rawStatus === 'Delivered' ? 100 : rawStatus === 'Pending' ? 15 : s.progress,
            }
          : s
      );
      return mockStore.find((s) => s.id === id);
    }
  );
  return { ...res, data: normalizeShipment(res.data) };
}

export async function updateShipmentLocations(trackingId, payload) {
  const { data } = await api.patch(
    `/shipments/${encodeURIComponent(trackingId)}/locations`,
    payload
  );
  return normalizeShipment(data);
}

export async function startGpsTracking(trackingId) {
  const { data } = await api.post(
    `/shipments/${encodeURIComponent(trackingId)}/gps/start`
  );
  return normalizeShipment(data);
}

export async function stopGpsTracking(trackingId) {
  const { data } = await api.post(
    `/shipments/${encodeURIComponent(trackingId)}/gps/stop`
  );
  return normalizeShipment(data);
}

export async function pushGpsLocation(trackingId, payload) {
  const { data } = await api.post(
    `/shipments/${encodeURIComponent(trackingId)}/gps`,
    payload
  );
  return data;
}

export async function getGpsHistory(trackingId) {
  const { data } = await api.get(
    `/shipments/${encodeURIComponent(trackingId)}/gps/history`
  );
  return data;
}

export async function listDrivers() {
  const { data } = await api.get('/auth/drivers');
  return Array.isArray(data) ? data : [];
}

export async function assignShipmentDriver(trackingId, driverUserId) {
  const { data } = await api.post(
    `/shipments/${encodeURIComponent(trackingId)}/assign-driver`,
    { driver_user_id: driverUserId }
  );
  return normalizeShipment(data);
}

export async function confirmShipmentLoading(trackingId, payload) {
  const { data } = await api.post(
    `/shipments/${encodeURIComponent(trackingId)}/confirm-loading`,
    payload
  );
  return normalizeShipment(data);
}

export async function getShipmentCustodyTimeline(trackingId) {
  const { data } = await api.get(
    `/shipments/${encodeURIComponent(trackingId)}/custody`
  );
  return Array.isArray(data) ? data : [];
}
