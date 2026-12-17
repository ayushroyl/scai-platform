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
