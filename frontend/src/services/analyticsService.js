import api, { executeWithFallback } from './api';

export async function runDemandForecast(payload) {
  return executeWithFallback(
    () => api.post('/analytics/demand-forecast', payload),
    () => null
  );
}

export async function runShipmentDelayCheck(payload) {
  return executeWithFallback(
    () => api.post('/analytics/shipment-delay', payload),
    () => null
  );
}

export async function runRouteOptimisation(payload = { n_customers: 15, enforce_time_windows: true }) {
  return executeWithFallback(
    () => api.post('/analytics/route-optimisation', payload),
    () => null
  );
}

export async function runAnomalyCheck(payload) {
  return executeWithFallback(
    () => api.post('/analytics/anomaly-check', payload),
    () => null
  );
}

export async function submitDisruptionEvent(eventPayload) {
  return executeWithFallback(
    () => api.post('/events', eventPayload),
    () => null
  );
}

export async function getWorkflows() {
  return executeWithFallback(
    () => api.get('/workflows'),
    () => []
  );
}
