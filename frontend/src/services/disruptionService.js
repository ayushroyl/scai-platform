import api, { executeWithFallback } from './api';
import { MOCK_DISRUPTIONS } from './mockData';

let mockStore = [...MOCK_DISRUPTIONS];

export async function getDisruptions() {
  return executeWithFallback(
    () => api.get('/disruptions'),
    () => [...mockStore]
  );
}

export async function updateDisruptionStatus(id, status, resolutionNotes) {
  return executeWithFallback(
    () => api.patch(`/disruptions/${id}`, { status, resolutionNotes }),
    () => {
      mockStore = mockStore.map((d) =>
        d.id === id
          ? {
              ...d,
              status,
              resolutionNotes: resolutionNotes || d.resolutionNotes,
            }
          : d
      );
      return mockStore.find((d) => d.id === id);
    }
  );
}

// Phase 6: Calamity & Recovery Orchestration APIs (live backend only)
export async function getIncidentsOverview() {
  const { data } = await api.get('/disruptions/incidents/overview');
  return data;
}

export async function getDisruptionIncidents(params = {}) {
  const { data } = await api.get('/disruptions/incidents', { params });
  return data;
}

export async function reportDisruptionIncident(payload) {
  const { data } = await api.post('/disruptions/incidents', payload);
  return data;
}

export async function verifyDisruptionIncident(id, payload) {
  const { data } = await api.post(`/disruptions/incidents/${id}/verify`, payload);
  return data;
}

export async function analyzeDisruptionImpact(id) {
  const { data } = await api.post(`/disruptions/incidents/${id}/impact`);
  return data;
}

export async function generateRecoveryPlans(id, payload = {}) {
  const { data } = await api.post(`/disruptions/incidents/${id}/recovery-plans`, payload);
  return data;
}

export async function getRecoveryPlans(id) {
  const { data } = await api.get(`/disruptions/incidents/${id}/recovery-plans`);
  return data;
}

export async function approveRecoveryPlan(planId) {
  const { data } = await api.post(`/recovery/plans/${planId}/approve`);
  return data;
}

export async function rejectRecoveryPlan(planId) {
  const { data } = await api.post(`/recovery/plans/${planId}/reject`);
  return data;
}

export async function executeRecoveryPlan(planId, idempotencyKey) {
  const { data } = await api.post(`/recovery/plans/${planId}/execute`, {
    idempotency_key: idempotencyKey,
  });
  return data;
}

export async function getRecoveryExecutions(disruptionId) {
  const { data } = await api.get('/recovery/executions', {
    params: disruptionId ? { disruption_id: disruptionId } : {},
  });
  return data;
}

// Stage 3: Driver Incident Reporting & Operator Incident Management
export async function reportDriverIncident(payload) {
  const { data } = await api.post('/disruptions/report', payload);
  return data;
}

export async function uploadIncidentEvidence(incidentId, file) {
  const formData = new FormData();
  formData.append('file', file);
  const { data } = await api.post(`/disruptions/${incidentId}/evidence`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return data;
}

export async function getMyDriverReports() {
  const { data } = await api.get('/disruptions/my-reports');
  return Array.isArray(data) ? data : [];
}

export async function getScopedDisruptions(params = {}) {
  const { data } = await api.get('/disruptions/incidents', { params });
  return Array.isArray(data) ? data : [];
}

export async function getDisruptionDetail(incidentId) {
  const { data } = await api.get(`/disruptions/${incidentId}`);
  return data;
}

export async function updateIncidentStatus(incidentId, status, notes = '') {
  const { data } = await api.patch(`/disruptions/${incidentId}/status`, {
    status,
    notes: notes || undefined,
  });
  return data;
}
