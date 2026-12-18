import { getApiBaseUrl, isForceDemoMode } from './api';

export function getWebSocketUrl() {
  const apiUrl = getApiBaseUrl();
  const base = apiUrl.replace(/\/api\/?$/, '');
  const wsBase = base.replace(/^http/i, 'ws');
  return `${wsBase}/ws/events`;
}

// Shared singleton WebSocket hub so all components/pages share ONE connection per tab.
const listeners = new Set();
const statusListeners = new Set();
let socket = null;
let retryTimer = null;
let connState = 'offline'; // 'connected' | 'reconnecting' | 'offline'
let hasConnectedOnce = false;

function setConnState(next) {
  connState = next;
  statusListeners.forEach((cb) => {
    try {
      cb(next);
    } catch {
      // Ignore listener errors
    }
  });
}

function ensureConnected() {
  const token = localStorage.getItem('scai_token');
  if (!token || token.startsWith('demo-scai-token-') || isForceDemoMode()) {
    setConnState('offline');
    return;
  }
  if (socket && socket.readyState <= WebSocket.OPEN) {
    return;
  }
  try {
    socket = new WebSocket(getWebSocketUrl());
    socket.onopen = () => {
      socket.send(JSON.stringify({ token }));
    };
    socket.onmessage = (msg) => {
      try {
        const data = JSON.parse(msg.data);
        if (data?.event === 'ready') {
          setConnState('connected');
          if (hasConnectedOnce) {
            // Trigger missed-event retrieval after reconnect
            listeners.forEach((cb) => cb({ event: 'resync' }));
          }
          hasConnectedOnce = true;
          return;
        }
        if (data?.event && data.event !== 'heartbeat') {
          listeners.forEach((cb) => cb(data));
        }
      } catch {
        // Ignore malformed frame
      }
    };
    socket.onclose = () => {
      socket = null;
      if (listeners.size > 0) {
        setConnState('reconnecting');
        if (!retryTimer) {
          retryTimer = setTimeout(() => {
            retryTimer = null;
            ensureConnected();
          }, 4000);
        }
      } else {
        setConnState('offline');
      }
    };
    socket.onerror = () => {
      socket?.close();
    };
  } catch {
    setConnState('offline');
  }
}

function maybeTeardown() {
  if (listeners.size > 0) return;
  if (retryTimer) {
    clearTimeout(retryTimer);
    retryTimer = null;
  }
  if (socket && socket.readyState <= WebSocket.OPEN) {
    socket.close();
  }
  socket = null;
  hasConnectedOnce = false;
  setConnState('offline');
}

export function subscribeRealtimeEvents(onEvent) {
  listeners.add(onEvent);
  ensureConnected();
  return () => {
    listeners.delete(onEvent);
    maybeTeardown();
  };
}

export function subscribeConnectionState(onState) {
  statusListeners.add(onState);
  onState(connState);
  return () => {
    statusListeners.delete(onState);
  };
}

export function sendWsAction(payload) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify(payload));
    return true;
  }
  return false;
}
