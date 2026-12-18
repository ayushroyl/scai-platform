import L from 'leaflet';
import {
  AlertTriangle,
  CheckCircle2,
  Navigation,
  Pause,
  Play,
  Radio,
  RotateCcw,
  ShieldAlert,
  Truck,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from 'react-leaflet';
import {
  fetchOsrmRoute,
  haversineDistanceKm,
  resolveLocationCoords,
} from '../services/osmService';
import {
  getGpsHistory,
  getShipmentHistory,
  pushGpsLocation,
  startGpsTracking,
  stopGpsTracking,
} from '../services/shipmentService';
import { subscribeRealtimeEvents } from '../services/websocketService';

const DEMO_STAGES = [
  { key: 'LOADED', label: 'Goods Loaded & Manifest Verified', pct: 0, note: 'Dispatch manifest verified at origin hub.' },
  { key: 'IN_TRANSIT', label: 'In Transit Along Route', pct: 25, note: 'Truck departed origin corridor.' },
  { key: 'RESTING', label: 'Scheduled Rest Stop', pct: 50, note: 'Driver paused at simulated highway rest stop.' },
  { key: 'IN_TRANSIT_RESUMED', label: 'In Transit (Resumed)', pct: 75, note: 'Journey resumed toward destination.' },
  { key: 'REACHED', label: 'Reached Destination', pct: 100, note: 'Truck arrived at destination bay.' },
  { key: 'DELIVERY_CONFIRMED', label: 'Delivery Confirmed', pct: 100, note: 'Receiver/operator confirmed handover (Demo).' },
];

const TRUCK_ICON = L.divIcon({
  className: 'scai-truck-pin',
  html: `<div style="background:#2563eb;border:2px solid #fff;border-radius:9999px;width:28px;height:28px;display:flex;align-items:center;justify-content:center;color:#fff;font-weight:bold;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,0.45)">T</div>`,
  iconSize: [28, 28],
  iconAnchor: [14, 14],
});

function FitRouteHelper({ points, fitTick }) {
  const map = useMap();
  useEffect(() => {
    if (!points || points.length === 0) return;
    if (points.length === 1) {
      map.setView(points[0], 11);
    } else {
      map.fitBounds(points, { padding: [28, 28] });
    }
  }, [map, points, fitTick]);
  return null;
}

export default function LiveTrackingPanel({
  shipment,
  canShareGps = false,
  onShipmentUpdated,
}) {
  const [mode, setMode] = useState('demo'); // 'demo' | 'real'
  const [originCoords, setOriginCoords] = useState(shipment?.originCoords || null);
  const [destCoords, setDestCoords] = useState(shipment?.destinationCoords || null);
  const [routePts, setRoutePts] = useState([]);
  const [routeIsRoad, setRouteIsRoad] = useState(false);

  // Demo state (isolated strictly from backend orders/inventory/notifications)
  const [demoRunning, setDemoRunning] = useState(false);
  const [demoPaused, setDemoPaused] = useState(false);
  const [demoStepIdx, setDemoStepIdx] = useState(0);
  const [demoDisruption, setDemoDisruption] = useState(false);
  const [demoTimeline, setDemoTimeline] = useState([]);
  const demoTimerRef = useRef(null);

  // Real GPS state
  const [gpsSharing, setGpsSharing] = useState(false);
  const [gpsError, setGpsError] = useState('');
  const [gpsHistory, setGpsHistory] = useState([]);
  const [realTimeline, setRealTimeline] = useState([]);
  const [showHistoryTrail, setShowHistoryTrail] = useState(true);
  const [fitTick, setFitTick] = useState(0);
  const watchIdRef = useRef(null);
  const lastPushMsRef = useRef(0);

function isValidCoord(c) {
  return (
    c &&
    typeof c.lat === 'number' &&
    typeof c.lng === 'number' &&
    Number.isFinite(c.lat) &&
    Number.isFinite(c.lng)
  );
}

  // Resolve origin/destination coordinates & fetch OSRM road route (or illustrative fallback)
  useEffect(() => {
    let active = true;
    async function initCoords() {
      if (!shipment) return;
      const oRes = await resolveLocationCoords(shipment.originCoords, shipment.origin);
      const dRes = await resolveLocationCoords(shipment.destinationCoords, shipment.destination);
      if (!active) return;
      const o = isValidCoord(oRes?.coords) ? oRes.coords : null;
      const d = isValidCoord(dRes?.coords) ? dRes.coords : null;
      setOriginCoords(o);
      setDestCoords(d);
      if (o && d) {
        const osrm = await fetchOsrmRoute(o, d);
        if (!active) return;
        if (osrm?.coords?.length > 1) {
          setRoutePts(osrm.coords);
          setRouteIsRoad(true);
        } else {
          setRoutePts([
            [o.lat, o.lng],
            [d.lat, d.lng],
          ]);
          setRouteIsRoad(false);
        }
      } else {
        setRoutePts([]);
        setRouteIsRoad(false);
      }
    }
    initCoords();
    return () => {
      active = false;
    };
  }, [shipment]);

  const loadRealTelemetry = useCallback(async () => {
    if (!shipment?.id) return;
    try {
      const [histRes, gpsRes] = await Promise.all([
        getShipmentHistory(shipment.id),
        getGpsHistory(shipment.id).catch(() => []),
      ]);
      setRealTimeline(Array.isArray(histRes?.data) ? histRes.data : []);
      setGpsHistory(Array.isArray(gpsRes) ? gpsRes : []);
    } catch {
      // Ignore if offline
    }
  }, [shipment?.id]);

  useEffect(() => {
    loadRealTelemetry();
    return subscribeRealtimeEvents((ev) => {
      if (
        (ev.event === 'shipment:gps' || ev.event === 'shipment:updated') &&
        ev.tracking_id === shipment?.id
      ) {
        loadRealTelemetry();
        onShipmentUpdated?.();
      }
    });
  }, [loadRealTelemetry, onShipmentUpdated, shipment?.id]);

  // Demo timer progression
  useEffect(() => {
    if (mode !== 'demo' || !demoRunning || demoPaused) {
      if (demoTimerRef.current) clearInterval(demoTimerRef.current);
      return;
    }
    demoTimerRef.current = setInterval(() => {
      setDemoStepIdx((prev) => {
        const next = prev + 1;
        if (next >= DEMO_STAGES.length) {
          setDemoRunning(false);
          return prev;
        }
        const stage = DEMO_STAGES[next];
        setDemoTimeline((tl) => [
          {
            id: `${stage.key}-${Date.now()}`,
            stage: stage.key,
            label: stage.label,
            note: demoDisruption && next === 2 ? 'Simulated road closure delay (+2h) at rest stop.' : stage.note,
            at: new Date().toLocaleTimeString(),
          },
          ...tl,
        ]);
        return next;
      });
    }, 2200);
    return () => {
      if (demoTimerRef.current) clearInterval(demoTimerRef.current);
    };
  }, [mode, demoRunning, demoPaused, demoDisruption]);

  const startDemo = () => {
    setMode('demo');
    setDemoStepIdx(0);
    setDemoPaused(false);
    setDemoRunning(true);
    setDemoTimeline([
      {
        id: `LOADED-${Date.now()}`,
        stage: 'LOADED',
        label: DEMO_STAGES[0].label,
        note: DEMO_STAGES[0].note,
        at: new Date().toLocaleTimeString(),
      },
    ]);
  };

  const resetDemo = () => {
    setDemoRunning(false);
    setDemoPaused(false);
    setDemoStepIdx(0);
    setDemoTimeline([]);
    setDemoDisruption(false);
  };

  const handleStartRealGps = async () => {
    setGpsError('');
    if (!navigator.geolocation) {
      setGpsError('Browser Geolocation API is unavailable on this device.');
      return;
    }
    try {
      await startGpsTracking(shipment.id);
      setGpsSharing(true);
      watchIdRef.current = navigator.geolocation.watchPosition(
        async (pos) => {
          const now = Date.now();
          if (now - lastPushMsRef.current < 4000) return;
          lastPushMsRef.current = now;
          try {
            await pushGpsLocation(shipment.id, {
              latitude: pos.coords.latitude,
              longitude: pos.coords.longitude,
              accuracy_meters: pos.coords.accuracy ?? null,
              speed_kmh: pos.coords.speed ? Math.max(0, pos.coords.speed * 3.6) : null,
              recorded_at: new Date(pos.timestamp || now).toISOString(),
              source: 'BROWSER_GEOLOCATION',
            });
            await loadRealTelemetry();
            onShipmentUpdated?.();
          } catch (err) {
            setGpsError(err?.response?.data?.detail || 'Failed to push GPS update.');
          }
        },
        (err) => {
          setGpsError(
            err.code === 1
              ? 'Location permission denied by browser/device.'
              : `GPS error: ${err.message}`
          );
          setGpsSharing(false);
        },
        { enableHighAccuracy: true, maximumAge: 10000, timeout: 15000 }
      );
      onShipmentUpdated?.();
    } catch (err) {
      setGpsError(err?.response?.data?.detail || 'Unable to enable GPS tracking.');
    }
  };

  const handleStopRealGps = async () => {
    if (watchIdRef.current !== null && navigator.geolocation) {
      navigator.geolocation.clearWatch(watchIdRef.current);
      watchIdRef.current = null;
    }
    setGpsSharing(false);
    try {
      await stopGpsTracking(shipment.id);
      await loadRealTelemetry();
      onShipmentUpdated?.();
    } catch {
      // Ignore
    }
  };

  useEffect(() => {
    if (
      gpsSharing &&
      (shipment?.rawStatus === 'DELIVERED' || shipment?.rawStatus === 'CANCELLED')
    ) {
      if (watchIdRef.current !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
      setGpsSharing(false);
    }
  }, [gpsSharing, shipment?.rawStatus]);

  useEffect(() => {
    return () => {
      if (watchIdRef.current !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(watchIdRef.current);
      }
    };
  }, []);

  const demoTruckPos = useMemo(() => {
    if (routePts.length === 0) return originCoords ? [originCoords.lat, originCoords.lng] : null;
    const pct = DEMO_STAGES[demoStepIdx]?.pct ?? 0;
    const idx = Math.min(routePts.length - 1, Math.round((pct / 100) * (routePts.length - 1)));
    return routePts[idx];
  }, [routePts, demoStepIdx, originCoords]);

  const realTruckPos = useMemo(() => {
    if (gpsHistory.length > 0) {
      return [gpsHistory[0].latitude, gpsHistory[0].longitude];
    }
    if (typeof shipment?.last_gps_lat === 'number' && typeof shipment?.last_gps_lng === 'number') {
      return [shipment.last_gps_lat, shipment.last_gps_lng];
    }
    return null;
  }, [gpsHistory, shipment?.last_gps_lat, shipment?.last_gps_lng]);

  const staleWarning = useMemo(() => {
    const ts = gpsHistory[0]?.recorded_at || shipment?.last_gps_at;
    if (!ts) return mode === 'real' ? 'No real GPS readings received yet.' : null;
    const ageMin = (Date.now() - new Date(ts).getTime()) / 60000;
    return ageMin > 5 ? `Stale GPS reading (${Math.round(ageMin)} min old).` : null;
  }, [gpsHistory, shipment?.last_gps_at, mode]);

  const activeTruckPos = mode === 'demo' ? demoTruckPos : realTruckPos;
  const mapCenter = activeTruckPos || (originCoords ? [originCoords.lat, originCoords.lng] : [12.9716, 77.5946]);
  const distKm = originCoords && destCoords ? Math.round(haversineDistanceKm(originCoords, destCoords)) : null;

  const locationFreshnessStatus = useMemo(() => {
    if (mode === 'demo') return 'DEMO / SIMULATED';
    if (!realTruckPos) return 'GPS UNAVAILABLE';
    const ts = gpsHistory[0]?.recorded_at || shipment?.last_gps_at;
    const ageMin = ts ? (Date.now() - new Date(ts).getTime()) / 60000 : Infinity;
    if (shipment?.gps_tracking_active && ageMin <= 5) return 'LIVE GPS';
    return 'LAST KNOWN LOCATION';
  }, [mode, realTruckPos, gpsHistory, shipment?.last_gps_at, shipment?.gps_tracking_active]);

  const gpsTrailPts = useMemo(
    () =>
      [...gpsHistory]
        .reverse()
        .filter((g) => typeof g.latitude === 'number' && typeof g.longitude === 'number')
        .map((g) => [g.latitude, g.longitude]),
    [gpsHistory]
  );

  const fitPoints = useMemo(() => {
    const pts = [...routePts];
    if (activeTruckPos) pts.push(activeTruckPos);
    return pts;
  }, [routePts, activeTruckPos]);

  return (
    <div className="scai-card p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 text-base font-semibold text-white">
            <Truck className="h-5 w-5 text-blue-400" />
            Live Tracking & Journey View — {shipment?.id}
          </h3>
          <p className="text-xs text-slate-400">
            {shipment?.origin} → {shipment?.destination}
            {distKm !== null ? ` (~${distKm} km)` : ''} ·{' '}
            {routeIsRoad ? 'OSRM Road Geometry' : 'Illustrative Straight-Line Route (Not Verified Road Navigation)'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
              locationFreshnessStatus === 'LIVE GPS'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                : locationFreshnessStatus === 'DEMO / SIMULATED'
                  ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                  : locationFreshnessStatus === 'LAST KNOWN LOCATION'
                    ? 'bg-blue-500/20 text-blue-300 border border-blue-500/40'
                    : 'bg-slate-800 text-slate-300 border border-slate-700'
            }`}
          >
            {locationFreshnessStatus}
          </span>
          <button
            type="button"
            onClick={() => setShowHistoryTrail((v) => !v)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            {showHistoryTrail ? 'Hide Trail' : 'Show Trail'}
          </button>
          <button
            type="button"
            onClick={() => setFitTick((n) => n + 1)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Fit Route
          </button>
          <button
            type="button"
            onClick={() => setMode('demo')}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              mode === 'demo'
                ? 'bg-amber-600 text-white'
                : 'border border-slate-700 bg-slate-900 text-slate-300'
            }`}
          >
            Demo Tracking Mode
          </button>
          <button
            type="button"
            onClick={() => setMode('real')}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              mode === 'real'
                ? 'bg-emerald-600 text-white'
                : 'border border-slate-700 bg-slate-900 text-slate-300'
            }`}
          >
            Real GPS Mode
          </button>
        </div>
      </div>

      {/* Explicit Mode Banner */}
      {mode === 'demo' ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/40 bg-amber-950/30 px-4 py-2.5 text-xs text-amber-200">
          <span>
            <strong>DEMO / SIMULATED TRACKING:</strong> Runs locally for visual demonstration only. Does not modify real inventory, orders, receipts, or send customer notifications.
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {!demoRunning ? (
              <button
                type="button"
                onClick={startDemo}
                className="inline-flex items-center gap-1 rounded bg-amber-600 px-3 py-1 font-semibold text-white hover:bg-amber-500"
              >
                <Play className="h-3.5 w-3.5" /> Start Demo
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setDemoPaused((p) => !p)}
                className="inline-flex items-center gap-1 rounded bg-blue-600 px-3 py-1 font-semibold text-white hover:bg-blue-500"
              >
                {demoPaused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
                {demoPaused ? 'Resume' : 'Pause'}
              </button>
            )}
            <button
              type="button"
              onClick={resetDemo}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 hover:bg-slate-800"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </button>
            <button
              type="button"
              onClick={() => setDemoDisruption((d) => !d)}
              className={`inline-flex items-center gap-1 rounded px-2.5 py-1 ${
                demoDisruption ? 'bg-rose-600 text-white' : 'border border-rose-500/40 text-rose-300'
              }`}
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              {demoDisruption ? 'Disruption Active' : 'Simulate Disruption'}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-4 py-2.5 text-xs text-emerald-200">
          <div className="space-y-0.5">
            <p>
              <strong>REAL GPS TRACKING:</strong> Opt-in browser geolocation tied strictly to this shipment ({shipment?.gps_tracking_active ? 'Active' : 'Inactive'}).
            </p>
            <p className="text-slate-300">
              Location access is only requested when you explicitly start GPS sharing, and stops automatically when you disable sharing or the shipment completes.
            </p>
            {staleWarning && <p className="text-amber-300">{staleWarning}</p>}
            {gpsError && <p className="text-rose-300">{gpsError}</p>}
          </div>
          {canShareGps && (
            <div className="flex gap-2">
              {!gpsSharing ? (
                <button
                  type="button"
                  onClick={handleStartRealGps}
                  className="inline-flex items-center gap-1 rounded bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-500"
                >
                  <Radio className="h-3.5 w-3.5" /> Share Real GPS
                </button>
              ) : (
                <button
                  type="button"
                  onClick={handleStopRealGps}
                  className="inline-flex items-center gap-1 rounded bg-rose-600 px-3 py-1.5 font-semibold text-white hover:bg-rose-500"
                >
                  Stop GPS Sharing
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {/* Map + Timeline */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2 h-80 overflow-hidden rounded-xl border border-slate-800">
          <MapContainer center={mapCenter} zoom={7} className="h-full w-full">
            <FitRouteHelper points={fitPoints} fitTick={fitTick} />
            <TileLayer
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              attribution="&copy; OpenStreetMap contributors"
            />
            {isValidCoord(originCoords) && (
              <Marker position={[originCoords.lat, originCoords.lng]}>
                <Popup>Origin: {shipment?.origin}</Popup>
              </Marker>
            )}
            {isValidCoord(destCoords) && (
              <Marker position={[destCoords.lat, destCoords.lng]}>
                <Popup>Destination: {shipment?.destination}</Popup>
              </Marker>
            )}
            {routePts.length > 1 && (
              <Polyline
                positions={routePts}
                pathOptions={{
                  color: mode === 'demo' && demoDisruption ? '#f43f5e' : '#3b82f6',
                  dashArray: routeIsRoad ? undefined : '6 6',
                  weight: 4,
                }}
              />
            )}
            {showHistoryTrail && mode === 'real' && gpsTrailPts.length > 1 && (
              <Polyline
                positions={gpsTrailPts}
                pathOptions={{ color: '#10b981', dashArray: '4 4', weight: 3 }}
              />
            )}
            {activeTruckPos && (
              <Marker position={activeTruckPos} icon={TRUCK_ICON}>
                <Popup>
                  {mode === 'demo'
                    ? `DEMO Truck (${DEMO_STAGES[demoStepIdx]?.key})`
                    : `Real GPS (${activeTruckPos[0].toFixed(4)}, ${activeTruckPos[1].toFixed(4)})`}
                </Popup>
              </Marker>
            )}
          </MapContainer>
        </div>

        <div className="space-y-3 rounded-xl border border-slate-800 bg-[#081020] p-4 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-white">
              {mode === 'demo' ? 'Demo Journey Timeline' : 'Real Event & GPS Timeline'}
            </span>
            {mode === 'demo' && (
              <span className="rounded bg-amber-500/20 px-2 py-0.5 text-[10px] text-amber-300">
                {DEMO_STAGES[demoStepIdx]?.pct ?? 0}%
              </span>
            )}
          </div>

          {mode === 'demo' ? (
            <div className="max-h-60 space-y-2 overflow-y-auto">
              {demoTimeline.length === 0 ? (
                <p className="text-slate-400">Click "Start Demo" to animate the 6-stage journey.</p>
              ) : (
                demoTimeline.map((ev) => (
                  <div key={ev.id} className="rounded border border-slate-800 bg-slate-900/60 p-2">
                    <p className="font-semibold text-blue-300">
                      {ev.stage} · {ev.at}
                    </p>
                    <p className="text-slate-300">{ev.note}</p>
                  </div>
                ))
              )}
            </div>
          ) : (
            <div className="max-h-60 space-y-2 overflow-y-auto">
              {realTimeline.length === 0 && gpsHistory.length === 0 ? (
                <p className="text-slate-400">No recorded shipment events or GPS updates yet.</p>
              ) : (
                <>
                  {gpsHistory.slice(0, 5).map((g) => (
                    <div key={`gps-${g.id}`} className="rounded border border-emerald-500/30 bg-emerald-950/20 p-2">
                      <p className="font-semibold text-emerald-300">
                        GPS ({g.latitude.toFixed(4)}, {g.longitude.toFixed(4)})
                      </p>
                      <p className="text-slate-400">{new Date(g.recorded_at).toLocaleString()}</p>
                    </div>
                  ))}
                  {realTimeline.map((ev) => (
                    <div key={`ev-${ev.id}`} className="rounded border border-slate-800 bg-slate-900/60 p-2">
                      <p className="font-semibold text-white">
                        {ev.new_status} · {ev.location}
                      </p>
                      <p className="text-slate-400">{ev.remarks}</p>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
