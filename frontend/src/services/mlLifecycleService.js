import api from './api';

export async function listMLModels() {
  const { data } = await api.get('/ml/models');
  return data;
}

export async function getMLModelDetail(modelName) {
  const { data } = await api.get(`/ml/models/${modelName}`);
  return data;
}

export async function listPendingCandidates() {
  const { data } = await api.get('/ml/models/pending-approval');
  return data;
}

export async function listTrainingJobs(params = {}) {
  const { data } = await api.get('/ml/training/jobs', { params });
  return data;
}

export async function startManualTraining(modelName) {
  const { data } = await api.post(`/ml/training/${modelName}/start`);
  return data;
}

export async function approveCandidate(modelName, version, reason) {
  const { data } = await api.post(`/ml/models/${modelName}/versions/${version}/approve`, {
    reason,
  });
  return data;
}

export async function rejectCandidate(modelName, version, reason) {
  const { data } = await api.post(`/ml/models/${modelName}/versions/${version}/reject`, {
    reason,
  });
  return data;
}

export async function promoteCandidate(modelName, version, reason, expectedCurrentVersion = null) {
  const { data } = await api.post(`/ml/models/${modelName}/versions/${version}/promote`, {
    reason,
    expected_current_version: expectedCurrentVersion,
  });
  return data;
}

export async function rollbackModel(modelName, targetVersion, reason) {
  const { data } = await api.post(`/ml/models/${modelName}/rollback`, {
    target_version: targetVersion,
    reason,
  });
  return data;
}

export async function getSchedulerStatus() {
  const { data } = await api.get('/ml/scheduler/status');
  return data;
}

export async function updateSchedulerConfig(payload) {
  const { data } = await api.patch('/ml/scheduler/config', payload);
  return data;
}
