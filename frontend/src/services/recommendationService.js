import api, { executeWithFallback } from './api';
import { MOCK_RECOMMENDATIONS } from './mockData';

let mockStore = [...MOCK_RECOMMENDATIONS];

export async function getRecommendations() {
  return executeWithFallback(
    () => api.get('/recommendations'),
    () => [...mockStore]
  );
}

export async function decideRecommendation(id, decision, note = '') {
  return executeWithFallback(
    () => api.post(`/recommendations/${id}/decision`, { decision, note }),
    () => {
      const status = decision === 'approve' ? 'Approved' : 'Rejected';
      mockStore = mockStore.map((rec) =>
        rec.id === id
          ? {
              ...rec,
              status,
              decisionNote: note,
              decidedAt: new Date().toISOString().slice(0, 16).replace('T', ' '),
            }
          : rec
      );
      return mockStore.find((rec) => rec.id === id);
    }
  );
}
