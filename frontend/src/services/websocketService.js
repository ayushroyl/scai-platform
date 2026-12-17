import { getApiBaseUrl, isForceDemoMode } from './api';

export function getWebSocketUrl() {
  const apiUrl = getApiBaseUrl();
  const base = apiUrl.replace(/\/api\/?$/, '');
  const wsBase = base.replace(/^http/i, 'ws');
  return `${wsBase}/ws/events`;
}

/**
 * Subscribe to near-real-time backend WebSocket updates (workflow, recommendations, shipments).
 * Returns an unsubscribe cleanup function.
 */
export function subscribeRealtimeEvents(onEvent) {
  const token = localStorage.getItem('scai_token');
  if (!token || token.startsWith('demo-scai-token-') || isForceDemoMode()) {
    return () => {};
  }

  let closedByCaller = false;
  let socket = null;
  let retryTimer = null;

  function connect() {
    if (closedByCaller) return;
    try {
      socket = new WebSocket(getWebSocketUrl());
      socket.onopen = () => {
        socket.send(JSON.stringify({ token }));
      };
      socket.onmessage = (msg) => {
        try {
          const data = JSON.parse(msg.data);
          if (data?.event && data.event !== 'ready' && data.event !== 'heartbeat') {
            onEvent(data);
          }
        } catch {
          // Ignore malformed frame
        }
      };
      socket.onclose = () => {
        if (!closedByCaller) {
          retryTimer = setTimeout(connect, 4000);
        }
      };
      socket.onerror = () => {
        socket?.close();
      };
    } catch {
      // Ignore connection errors when backend is offline
    }
  }

  connect();

  return () => {
    closedByCaller = true;
    if (retryTimer) clearTimeout(retryTimer);
    if (socket && socket.readyState <= WebSocket.OPEN) {
      socket.close();
    }
  };
}
