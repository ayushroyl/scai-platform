import L from 'leaflet';
import {
  Coffee,
  MapPin,
  Navigation,
  PackageCheck,
  Play,
  RotateCcw,
  Truck,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CircleMarker,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from 'react-leaflet';
import { getDistributors } from '../services/distributorService';
import {
  DEFAULT_CUSTOMER_DESTINATION,
  KARNATAKA_CITIES,
  OPERATOR_ORIGIN_HUB,
  fetchOsrmRoute,
} from '../services/osmService';

const OSM_TILE_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

const LOCATION_STORAGE_KEY = 'scai_customer_delivery_city';

export const NAV_STAGES = [
  {
    id: 'truck_loaded',
    label: 'Truck Loaded',
    detail: 'Cargo sealed at operator hub — departure ready.',
    progress: 0,
    icon: PackageCheck,
    color: '#3b82f6',
  },
  {
    id: 'resting',
    label: 'Resting',
    detail: 'Driver rest stop mid-corridor before final leg.',
    progress: 0.52,
    icon: Coffee,
    color: '#f59e0b',
  },
  {
    id: 'reached',
    label: 'Reached',
    detail: 'Shipment arrived at your delivery location.',
    progress: 1,
    icon: MapPin,
    color: '#10b981',
  },
];

function createTruckIcon(color = '#3b82f6') {
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 36 36">
      <circle cx="18" cy="18" r="16" fill="${color}" stroke="#ffffff" stroke-width="2"/>
      <path d="M8 20h12v-7h6l4 4v3h-2.2a2.8 2.8 0 0 1-5.6 0H13.8a2.8 2.8 0 0 1-5.6 0H8v0z"
            fill="#0b1426" opacity="0.9"/>
      <circle cx="12" cy="23" r="2.2" fill="#e2e8f0"/>
      <circle cx="24" cy="23" r="2.2" fill="#e2e8f0"/>
    </svg>
  `.trim();
  return L.divIcon({
    className: 'scai-truck-pin',
    html: svg,
    iconSize: [36, 36],
    iconAnchor: [18, 18],
    popupAnchor: [0, -16],
  });
}

function FitBounds({ points }) {
  const map = useMap();
  useEffect(() => {
    if (!points?.length) return;
    if (points.length === 1) {
      map.setView([points[0].lat, points[0].lng], 8);
      return;
    }
    const bounds = L.latLngBounds(points.map((p) => [p.lat, p.lng]));
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [48, 48], maxZoom: 10 });
    }
  }, [map, points]);
  return null;
}

function pointAlongPath(path, t) {
  if (!path?.length) return null;
  if (t <= 0) return { lat: path[0][0], lng: path[0][1] };
  if (t >= 1) {
    const last = path[path.length - 1];
    return { lat: last[0], lng: last[1] };
  }

  let total = 0;
  const segs = [];
  for (let i = 1; i < path.length; i += 1) {
    const a = path[i - 1];
    const b = path[i];
    const d = Math.hypot(b[0] - a[0], b[1] - a[1]);
    segs.push({ a, b, d });
    total += d;
  }
  if (total <= 0) return { lat: path[0][0], lng: path[0][1] };

  let remain = total * t;
  for (const seg of segs) {
    if (remain <= seg.d) {
      const r = seg.d === 0 ? 0 : remain / seg.d;
      return {
        lat: seg.a[0] + (seg.b[0] - seg.a[0]) * r,
        lng: seg.a[1] + (seg.b[1] - seg.a[1]) * r,
      };
    }
    remain -= seg.d;
  }
  const last = path[path.length - 1];
  return { lat: last[0], lng: last[1] };
}

function loadSavedDestination() {
  try {
    const saved = localStorage.getItem(LOCATION_STORAGE_KEY);
    if (saved && KARNATAKA_CITIES.some((c) => c.name === saved)) return saved;
  } catch {
    // ignore
  }
  return DEFAULT_CUSTOMER_DESTINATION.name;
}

/**
 * Customer-facing live navigation demo.
 * Origin is always the operator hub; customer sets delivery city.
 */
export default function LiveNavigationDemo({
  orderNumber,
  mode = 'customer',
  compact = false,
}) {
  const isCustomer = mode === 'customer';
  const [destinationName, setDestinationName] = useState(loadSavedDestination);
  const [originName] = useState(OPERATOR_ORIGIN_HUB.name);
  const [routePath, setRoutePath] = useState([]);
  const [routeMeta, setRouteMeta] = useState(null);
  const [loadingRoute, setLoadingRoute] = useState(false);
  const [routeError, setRouteError] = useState('');
  const [stageIndex, setStageIndex] = useState(-1);
  const [running, setRunning] = useState(false);
  const [truckProgress, setTruckProgress] = useState(0);
  const [distributors, setDistributors] = useState([]);
  const animRef = useRef(null);
  const stageTimerRef = useRef(null);

  useEffect(() => {
    getDistributors()
      .then((rows) => {
        if (Array.isArray(rows)) {
          setDistributors(
            rows.filter(
              (d) =>
                d.partnership_status === 'ACTIVE' &&
                typeof d.latitude === 'number' &&
                typeof d.longitude === 'number'
            )
          );
        }
      })
      .catch(() => {});
  }, []);

  const origin = useMemo(
    () => KARNATAKA_CITIES.find((c) => c.name === originName) || OPERATOR_ORIGIN_HUB,
    [originName]
  );
  const destination = useMemo(
    () =>
      KARNATAKA_CITIES.find((c) => c.name === destinationName) ||
      DEFAULT_CUSTOMER_DESTINATION,
    [destinationName]
  );

  const activeStage = stageIndex >= 0 ? NAV_STAGES[stageIndex] : null;
  const truckIcon = useMemo(
    () => createTruckIcon(activeStage?.color || '#64748b'),
    [activeStage?.color]
  );

  const truckPos = useMemo(
    () => pointAlongPath(routePath, truckProgress),
    [routePath, truckProgress]
  );

  const fitPoints = useMemo(
    () => [
      { lat: origin.lat, lng: origin.lng },
      { lat: destination.lat, lng: destination.lng },
    ],
    [origin, destination]
  );

  useEffect(() => {
    let cancelled = false;
    async function loadRoute() {
      setLoadingRoute(true);
      setRouteError('');
      setStageIndex(-1);
      setTruckProgress(0);
      setRunning(false);
      const res = await fetchOsrmRoute(
        { lat: origin.lat, lng: origin.lng },
        { lat: destination.lat, lng: destination.lng }
      );
      if (cancelled) return;
      if (res.status === 'OK' && res.path?.length > 1) {
        setRoutePath(res.path);
        setRouteMeta({
          distanceText: res.distanceText,
          durationText: res.durationText,
          note: 'OSRM road corridor',
        });
      } else {
        setRoutePath([
          [origin.lat, origin.lng],
          [destination.lat, destination.lng],
        ]);
        setRouteMeta({
          distanceText: res.distanceText || '',
          durationText: '',
          note: res.message || 'Direct corridor preview',
        });
        if (res.status !== 'OK') {
          setRouteError(res.message || 'Using straight-line preview.');
        }
      }
      setLoadingRoute(false);
    }
    loadRoute();
    return () => {
      cancelled = true;
    };
  }, [origin, destination]);

  useEffect(() => {
    return () => {
      if (animRef.current) cancelAnimationFrame(animRef.current);
      if (stageTimerRef.current) clearTimeout(stageTimerRef.current);
    };
  }, []);

  const animateToProgress = useCallback((from, to, durationMs = 2200) => {
    return new Promise((resolve) => {
      if (animRef.current) cancelAnimationFrame(animRef.current);
      const start = performance.now();
      const step = (now) => {
        const t = Math.min(1, (now - start) / durationMs);
        const eased = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
        setTruckProgress(from + (to - from) * eased);
        if (t < 1) {
          animRef.current = requestAnimationFrame(step);
        } else {
          animRef.current = null;
          resolve();
        }
      };
      animRef.current = requestAnimationFrame(step);
    });
  }, []);

  const runDemo = useCallback(async () => {
    if (running || !routePath.length) return;
    setRunning(true);
    setStageIndex(0);
    setTruckProgress(0);

    for (let i = 0; i < NAV_STAGES.length; i += 1) {
      setStageIndex(i);
      const target = NAV_STAGES[i].progress;
      const from = i === 0 ? 0 : NAV_STAGES[i - 1].progress;
      await animateToProgress(from, target, i === 0 ? 600 : 2600);
      // Pause so judges can read the stage label
      await new Promise((r) => {
        stageTimerRef.current = setTimeout(r, i === NAV_STAGES.length - 1 ? 400 : 1400);
      });
    }

    setRunning(false);
  }, [animateToProgress, routePath.length, running]);

  const resetDemo = useCallback(() => {
    if (animRef.current) cancelAnimationFrame(animRef.current);
    if (stageTimerRef.current) clearTimeout(stageTimerRef.current);
    setRunning(false);
    setStageIndex(-1);
    setTruckProgress(0);
  }, []);

  const handleDestinationChange = (name) => {
    setDestinationName(name);
    try {
      localStorage.setItem(LOCATION_STORAGE_KEY, name);
    } catch {
      // ignore
    }
    resetDemo();
  };

  return (
    <div
      className={`rounded-xl border border-slate-800 bg-slate-900/50 ${
        compact ? 'p-3 space-y-3' : 'p-4 space-y-4'
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <Navigation className="h-4 w-4 text-cyan-400" />
            Live Navigation Tracking
            {orderNumber ? (
              <span className="font-normal text-slate-400">· {orderNumber}</span>
            ) : null}
          </h3>
          <p className="mt-1 text-xs text-slate-400">
            {isCustomer
              ? 'Set your delivery city. Goods depart from the operator hub and move along the live OSRM route.'
              : 'Operator origin is fixed at the warehouse hub. Preview how customers see in-transit stages.'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={runDemo}
            disabled={running || loadingRoute || !routePath.length}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            {running ? 'Demo Running…' : 'Demo'}
          </button>
          <button
            type="button"
            onClick={resetDemo}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-xs">
          <span className="mb-1 block font-medium uppercase tracking-wider text-slate-400">
            Operator origin (warehouse)
          </span>
          <div className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-slate-200">
            <Truck className="h-4 w-4 text-indigo-400" />
            {origin.label}
            <span className="ml-auto rounded bg-indigo-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-indigo-300">
              Operator
            </span>
          </div>
        </label>
        <label className="block text-xs">
          <span className="mb-1 block font-medium uppercase tracking-wider text-slate-400">
            Your delivery location
          </span>
          <select
            value={destinationName}
            onChange={(e) => handleDestinationChange(e.target.value)}
            disabled={!isCustomer || running}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
          >
            {KARNATAKA_CITIES.filter((c) => c.name !== originName).map((city) => (
              <option key={city.name} value={city.name}>
                {city.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {/* Stage timeline */}
      <div className="grid grid-cols-3 gap-2">
        {NAV_STAGES.map((stage, idx) => {
          const Icon = stage.icon;
          const active = stageIndex === idx;
          const done = stageIndex > idx;
          return (
            <div
              key={stage.id}
              className={`rounded-lg border px-2.5 py-2 text-center transition ${
                active
                  ? 'border-cyan-500/60 bg-cyan-950/40'
                  : done
                  ? 'border-emerald-500/30 bg-emerald-950/20'
                  : 'border-slate-800 bg-slate-950/40'
              }`}
            >
              <Icon
                className={`mx-auto h-4 w-4 ${
                  active ? 'text-cyan-300' : done ? 'text-emerald-400' : 'text-slate-500'
                }`}
              />
              <p
                className={`mt-1 text-[11px] font-semibold ${
                  active ? 'text-white' : 'text-slate-400'
                }`}
              >
                {stage.label}
              </p>
            </div>
          );
        })}
      </div>

      {activeStage && (
        <div
          className="rounded-lg border px-3 py-2 text-xs"
          style={{
            borderColor: `${activeStage.color}66`,
            background: `${activeStage.color}14`,
            color: '#e2e8f0',
          }}
        >
          <strong style={{ color: activeStage.color }}>{activeStage.label}:</strong>{' '}
          {activeStage.detail}
        </div>
      )}

      <div className="relative h-[280px] overflow-hidden rounded-lg border border-slate-800 bg-[#060c1a] sm:h-[320px]">
        {loadingRoute && (
          <div className="absolute inset-0 z-10 flex items-center justify-center bg-[#060c1a]/80 text-xs text-slate-300">
            Resolving road route…
          </div>
        )}
        <MapContainer
          center={[origin.lat, origin.lng]}
          zoom={7}
          minZoom={5}
          zoomControl={false}
          className="h-full w-full z-0"
        >
          <TileLayer url={OSM_TILE_URL} attribution={OSM_ATTRIBUTION} />
          <FitBounds points={fitPoints} />

          {routePath.length > 1 && (
            <Polyline
              positions={routePath}
              pathOptions={{
                color: '#f97316',
                weight: 4,
                opacity: 0.9,
              }}
            />
          )}

          <CircleMarker
            center={[origin.lat, origin.lng]}
            radius={8}
            pathOptions={{ color: '#fff', weight: 2, fillColor: '#6366f1', fillOpacity: 0.95 }}
          >
            <Popup>
              <div className="text-xs">
                <strong>Origin · Operator Hub</strong>
                <p>{origin.label}</p>
              </div>
            </Popup>
          </CircleMarker>

          <CircleMarker
            center={[destination.lat, destination.lng]}
            radius={8}
            pathOptions={{ color: '#fff', weight: 2, fillColor: '#06b6d4', fillOpacity: 0.95 }}
          >
            <Popup>
              <div className="text-xs">
                <strong>Destination · Your location</strong>
                <p>{destination.label}</p>
              </div>
            </Popup>
          </CircleMarker>

          {distributors.map((d) => (
            <CircleMarker
              key={`demo-dist-${d.id}`}
              center={[d.latitude, d.longitude]}
              radius={6}
              pathOptions={{ color: '#fff', weight: 1.5, fillColor: '#a855f7', fillOpacity: 0.9 }}
            >
              <Popup>
                <div className="text-xs">
                  <strong>Partner Distributor · {d.distributor_code}</strong>
                  <p>{d.name}</p>
                  <p className="text-slate-400">
                    {d.location} · Reliability: {Math.round((d.reliability_score || 0) * 100)}%
                  </p>
                </div>
              </Popup>
            </CircleMarker>
          ))}

          {truckPos && stageIndex >= 0 && (
            <Marker position={[truckPos.lat, truckPos.lng]} icon={truckIcon}>
              <Popup>
                <div className="text-xs space-y-1">
                  <p className="font-semibold">{activeStage?.label || 'In transit'}</p>
                  <p>
                    {origin.name} → {destination.name}
                  </p>
                  <p>{Math.round(truckProgress * 100)}% of corridor</p>
                </div>
              </Popup>
            </Marker>
          )}
        </MapContainer>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <span>
          Route: <span className="text-slate-200">{origin.name}</span> →{' '}
          <span className="text-slate-200">{destination.name}</span>
          {routeMeta?.distanceText ? ` · ${routeMeta.distanceText}` : ''}
          {routeMeta?.durationText ? ` · ${routeMeta.durationText}` : ''}
        </span>
        {routeError ? <span className="text-amber-300">{routeError}</span> : null}
      </div>
    </div>
  );
}
