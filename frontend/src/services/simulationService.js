import api from './api';

export async function getRiskOverview() {
  const { data } = await api.get('/risk/overview');
  return data;
}

export async function runWhatIfSimulation(payload) {
  const { data } = await api.post('/simulations', payload);
  return data;
}

export async function getSimulations() {
  const { data } = await api.get('/simulations');
  return Array.isArray(data) ? data : [];
}

export async function getSimulationDetail(simId) {
  const { data } = await api.get(`/simulations/${simId}`);
  return data;
}

export async function compareSimulations(simulationIds) {
  const { data } = await api.post('/simulations/compare', {
    simulation_ids: simulationIds,
  });
  return data;
}
