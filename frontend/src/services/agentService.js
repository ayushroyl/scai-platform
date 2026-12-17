import api, { executeWithFallback } from './api';
import { MOCK_AGENTS, MOCK_AGENT_LOGS } from './mockData';

export async function getAgents() {
  return executeWithFallback(
    () => api.get('/agents'),
    () => ({
      agents: [...MOCK_AGENTS],
      logs: [...MOCK_AGENT_LOGS],
    })
  );
}

export async function triggerAgentSync(agentId) {
  return executeWithFallback(
    () => api.post(`/agents/${agentId}/execute`),
    () => ({
      executed: false,
      simulated: true,
      message:
        'Backend AI agent runtime is unavailable. Real agent execution was not performed.',
    })
  );
}
