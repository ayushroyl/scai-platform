import L from 'leaflet';
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png';
import markerIcon from 'leaflet/dist/images/marker-icon.png';
import markerShadow from 'leaflet/dist/images/marker-shadow.png';
import {
  AlertTriangle,
  Crosshair,
  LocateFixed,
  MapPin,
  Maximize2,
  Navigation,
  RefreshCw,
  Route,
  Search,
  ZoomIn,
  ZoomOut,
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
  useMapEvents,
} from 'react-leaflet';
import { getDistributors } from '../services/distributorService';
import {
  KARNATAKA_CITIES,
  fetchOsrmRoute,
  resolveLocationCoords,
  reverseGeocodeCoords,
  searchLocations,
} from '../services/osmService';
import StatusBadge from './StatusBadge';

// Fix default Leaflet marker asset URLs under Vite bundling
delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
});

const STATUS_COLORS = {
  'In Transit': '#3b82f6',
  Delivered: '#10b981',
  Delayed: '#f43f5e',
  Pending: '#f59e0b',
};

const OSM_TILE_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

function createPinDivIcon(color, label, size = 30) {
  const height = Math.round((size * 40) / 32);
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${height}" viewBox="0 0 32 40">
      <path d="M16 1C8.27 1 2 7.27 2 15c0 10.5 14 24 14 24s14-13.5 14-24c0-7.73-6.27-14-14-14z"
            fill="${color}" stroke="#ffffff" stroke-width="2"/>
      <circle cx="16" cy="14" r="7" fill="#0b1426" fill-opacity="0.35"/>
      <text x="16" y="18" text-anchor="middle" fill="#ffffff"
            font-family="Arial,sans-serif" font-size="10" font-weight="bold">${label}</text>
    </svg>
  `.trim();

  return L.divIcon({
    className: 'scai-custom-pin',
    html: svg,
    iconSize: [size, height],
    iconAnchor: [size / 2, height],
    popupAnchor: [0, -height + 6],
  });
}

function ShipmentPopupContent({ shipment, markerRole, locationText, routeMeta }) {
  const isDelay = shipment.delayed || shipment.delayHours > 0;
  return (
    <div className="min-w-[220px] max-w-[270px] space-y-1.5 text-xs text-slate-200">
      <div className="flex items-center justify-between gap-2">
        <strong className="text-sm text-white">{shipment.id}</strong>
        <StatusBadge status={shipment.status} />
      </div>
      <p className="font-semibold text-blue-300">{markerRole}</p>
      {(markerRole.includes('Current') || markerRole.includes('Last Reported')) && (
        <p className="text-[11px] text-slate-400">
          {shipment.hasLiveGps
            ? 'Live GPS Coordinate'
            : 'Last Reported Location (Live GPS unavailable)'}
        </p>
      )}
      <p>
        <span className="text-slate-400">Location:</span> {locationText}
      </p>
      <p>
        <span className="text-slate-400">Route:</span> {shipment.origin} &rarr;{' '}
        {shipment.destination}
      </p>
      <p>
        <span className="text-slate-400">Expected Arrival:</span>{' '}
        {shipment.expectedDelivery || 'TBD'}
      </p>
      <p>
        <span className="text-slate-400">Delay Status:</span>{' '}
        {isDelay ? (
          <span className="font-semibold text-rose-400">
            Delayed (+{shipment.delayHours || 8} hrs)
          </span>
        ) : (
          <span className="font-semibold text-emerald-400">On Schedule</span>
        )}
      </p>
      {routeMeta?.distanceText && (
        <p className="text-cyan-300">
          Distance: {routeMeta.distanceText}
          {routeMeta.durationText ? ` • Drive ETA: ${routeMeta.durationText}` : ''}
        </p>
      )}
      {shipment.lastReportedAt && (
        <p className="text-[11px] text-slate-400">
          Reported: {shipment.lastReportedAt}
        </p>
      )}
    </div>
  );
}

function MapController({ onMapReady, pickMode, onMapPick }) {
  const map = useMap();

  useEffect(() => {
    onMapReady(map);
  }, [map, onMapReady]);

  useMapEvents({
    click(e) {
      if (pickMode && onMapPick) {
        onMapPick({ lat: e.latlng.lat, lng: e.latlng.lng });
      }
    },
  });

  return null;
}

export default function ShipmentMap({
  shipments = [],
  selectedShipment,
  onSelectShipment,
  onOpenDetails,
  onUsePickedLocation,
}) {
  const mapRef = useRef(null);

  const [mapTheme, setMapTheme] = useState('dark');
  const [tileError, setTileError] = useState('');
  const [resolving, setResolving] = useState(false);
  const [overviewMarkers, setOverviewMarkers] = useState([]);
  const [activeRouteData, setActiveRouteData] = useState(null);
  const [locationNotices, setLocationNotices] = useState([]);

  // Location Search & Browser Geolocation & Map Picking states
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState([]);
  const [searchingPlace, setSearchingPlace] = useState(false);
  const [searchedPin, setSearchedPin] = useState(null);
  const [userPin, setUserPin] = useState(null);
  const [locatingUser, setLocatingUser] = useState(false);
  const [pickMode, setPickMode] = useState(false);
  const [pickedPoint, setPickedPoint] = useState(null);
  const [toolError, setToolError] = useState('');
  const [customOrigin, setCustomOrigin] = useState('');
  const [customDestination, setCustomDestination] = useState('');
  const [customRouteData, setCustomRouteData] = useState(null);
  const [distributors, setDistributors] = useState([]);
  const [showDistributors, setShowDistributors] = useState(true);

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

  const activeShipment = useMemo(() => {
    if (selectedShipment && shipments.some((s) => s.id === selectedShipment.id)) {
      return shipments.find((s) => s.id === selectedShipment.id);
    }
    return shipments[0] || null;
  }, [shipments, selectedShipment]);

  const handleMapReady = useCallback((mapInstance) => {
    mapRef.current = mapInstance;
  }, []);

  const fitBoundsList = useCallback((points, padding = [55, 55]) => {
    const map = mapRef.current;
    if (!map || !points || points.length === 0) return;
    if (points.length === 1) {
      map.setView([points[0].lat, points[0].lng], 7);
      return;
    }
    const bounds = L.latLngBounds(points.map((p) => [p.lat, p.lng]));
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding, maxZoom: 12 });
    }
  }, []);

  const handleFitRoute = useCallback(() => {
    if (!activeRouteData) return;
    const pts = [];
    if (activeRouteData.origin?.coords) pts.push(activeRouteData.origin.coords);
    if (activeRouteData.current?.coords) pts.push(activeRouteData.current.coords);
    if (activeRouteData.destination?.coords) pts.push(activeRouteData.destination.coords);
    fitBoundsList(pts);
  }, [activeRouteData, fitBoundsList]);

  const handleFitAll = useCallback(() => {
    const pts = KARNATAKA_CITIES.map((c) => ({ lat: c.lat, lng: c.lng }));
    overviewMarkers.forEach((m) => pts.push(m.coords));
    if (activeRouteData?.origin?.coords) pts.push(activeRouteData.origin.coords);
    if (activeRouteData?.current?.coords) pts.push(activeRouteData.current.coords);
    if (activeRouteData?.destination?.coords) pts.push(activeRouteData.destination.coords);
    fitBoundsList(pts);
  }, [overviewMarkers, activeRouteData, fitBoundsList]);

  const handleZoom = useCallback((delta) => {
    const map = mapRef.current;
    if (!map) return;
    const next = Math.max(2, Math.min(18, map.getZoom() + delta));
    map.setZoom(next);
  }, []);

  // Resolve all shipment markers + active route via OSM Nominatim & OSRM
  useEffect(() => {
    let cancelled = false;

    async function loadMapData() {
      if (shipments.length === 0) {
        setOverviewMarkers([]);
        setActiveRouteData(null);
        setLocationNotices([]);
        return;
      }

      setResolving(true);
      const notices = [];
      const resolvedOverview = [];

      for (const shp of shipments) {
        if (activeShipment && shp.id === activeShipment.id) continue;
        const hasCurrentLabel = Boolean(
          (shp.currentLocation || '').trim() || shp.currentCoords
        );
        const res = hasCurrentLabel
          ? await resolveLocationCoords(shp.currentCoords, shp.currentLocation)
          : await resolveLocationCoords(shp.originCoords, shp.origin);

        if (cancelled) return;
        if (res.unavailable || !res.coords) {
          notices.push(
            `${shp.id}: Coordinates unavailable for "${shp.currentLocation || shp.origin}".`
          );
          continue;
        }
        resolvedOverview.push({
          shipment: shp,
          coords: res.coords,
          label: res.label,
          role: hasCurrentLabel
            ? shp.hasLiveGps
              ? 'Current Location (Live GPS)'
              : 'Last Reported Location'
            : 'Origin Location (No transit report yet)',
        });
      }

      if (cancelled) return;
      setOverviewMarkers(resolvedOverview);

      if (activeShipment) {
        const originRes = await resolveLocationCoords(
          activeShipment.originCoords,
          activeShipment.origin
        );
        const destRes = await resolveLocationCoords(
          activeShipment.destinationCoords,
          activeShipment.destination
        );
        const currentRes =
          activeShipment.currentCoords ||
          (activeShipment.currentLocation || '').trim()
            ? await resolveLocationCoords(
                activeShipment.currentCoords,
                activeShipment.currentLocation
              )
            : {
                coords: null,
                unavailable: true,
                reason:
                  'No current or last reported location has been logged for this shipment.',
              };

        if (cancelled) return;

        if (originRes.unavailable) {
          notices.push(`${activeShipment.id} Origin unavailable: ${originRes.reason}`);
        }
        if (destRes.unavailable) {
          notices.push(
            `${activeShipment.id} Destination unavailable: ${destRes.reason}`
          );
        }
        if (currentRes.unavailable) {
          notices.push(
            `${activeShipment.id}: Current / last reported location unavailable (${currentRes.reason}).`
          );
        }

        let routeMeta = null;
        let routePositions = [];
        let isRoadRoute = false;

        if (originRes.coords && destRes.coords) {
          const osrm = await fetchOsrmRoute(originRes.coords, destRes.coords);
          if (cancelled) return;

          if (osrm.status === 'OK' && osrm.path?.length > 1) {
            isRoadRoute = true;
            routePositions = osrm.path;
            routeMeta = {
              distanceText: osrm.distanceText,
              durationText: osrm.durationText,
              note: 'OSRM OpenStreetMap road route',
            };
          } else {
            isRoadRoute = false;
            routePositions = [[originRes.coords.lat, originRes.coords.lng]];
            if (currentRes.coords) {
              routePositions.push([currentRes.coords.lat, currentRes.coords.lng]);
            }
            routePositions.push([destRes.coords.lat, destRes.coords.lng]);
            routeMeta = {
              distanceText: osrm.distanceText,
              durationText: '',
              note: osrm.message,
            };
          }
        }

        const nextRouteData = {
          shipment: activeShipment,
          origin: originRes.coords ? originRes : null,
          destination: destRes.coords ? destRes : null,
          current: currentRes.coords ? currentRes : null,
          routePositions,
          isRoadRoute,
          routeMeta,
        };
        setActiveRouteData(nextRouteData);

        const pts = [];
        if (originRes.coords) pts.push(originRes.coords);
        if (currentRes.coords) pts.push(currentRes.coords);
        if (destRes.coords) pts.push(destRes.coords);
        fitBoundsList(pts);
      } else {
        setActiveRouteData(null);
      }

      setLocationNotices(notices);
      setResolving(false);
    }

    loadMapData();

    return () => {
      cancelled = true;
    };
  }, [shipments, activeShipment, fitBoundsList]);

  // Draw custom origin -> destination preview route when both dropdowns are selected
  useEffect(() => {
    if (!customOrigin || !customDestination || customOrigin === customDestination) {
      setCustomRouteData(null);
      return;
    }

    let cancelled = false;
    async function computeCustomRoute() {
      const originCity = KARNATAKA_CITIES.find((c) => c.name === customOrigin);
      const destCity = KARNATAKA_CITIES.find((c) => c.name === customDestination);
      if (!originCity || !destCity) return;

      const osrm = await fetchOsrmRoute(originCity, destCity);
      if (cancelled) return;

      const positions =
        osrm.status === 'OK' && osrm.path?.length > 1
          ? osrm.path
          : [
              [originCity.lat, originCity.lng],
              [destCity.lat, destCity.lng],
            ];

      setCustomRouteData({
        origin: originCity,
        destination: destCity,
        positions,
        isRoadRoute: osrm.status === 'OK',
        distanceText: osrm.distanceText,
        durationText: osrm.durationText,
      });
      fitBoundsList([originCity, destCity]);
    }

    computeCustomRoute();
    return () => {
      cancelled = true;
    };
  }, [customOrigin, customDestination, fitBoundsList]);

  async function handlePlaceSearch(e) {
    e.preventDefault();
    setToolError('');
    if (!searchQuery.trim()) return;
    setSearchingPlace(true);
    try {
      const results = await searchLocations(searchQuery);
      setSearchResults(results);
      if (results.length === 0) {
        setToolError(`No OpenStreetMap matches found for "${searchQuery}".`);
      } else {
        const first = results[0];
        setSearchedPin(first);
        mapRef.current?.setView([first.lat, first.lng], 9);
      }
    } catch (err) {
      setToolError(err?.message || 'OpenStreetMap location search failed.');
    } finally {
      setSearchingPlace(false);
    }
  }

  function handleSelectSearchResult(place) {
    setSearchedPin(place);
    setSearchResults([]);
    mapRef.current?.setView([place.lat, place.lng], 10);
  }

  function handleLocateUser() {
    setToolError('');
    if (!navigator.geolocation) {
      setToolError('Browser geolocation is not supported on this device.');
      return;
    }
    setLocatingUser(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const coords = {
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
        };
        const label = await reverseGeocodeCoords(coords.lat, coords.lng);
        setUserPin({ ...coords, label });
        mapRef.current?.setView([coords.lat, coords.lng], 11);
        setLocatingUser(false);
      },
      (err) => {
        setToolError(
          err.code === 1
            ? 'Location permission denied. Enable browser location access to detect your current position.'
            : `Unable to detect current location: ${err.message}`
        );
        setLocatingUser(false);
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  async function handleMapPick(coords) {
    setPickMode(false);
    const label = await reverseGeocodeCoords(coords.lat, coords.lng);
    setPickedPoint({ ...coords, label });
  }

  const originPinIcon = useMemo(() => createPinDivIcon('#6366f1', 'O', 30), []);
  const destPinIcon = useMemo(() => createPinDivIcon('#06b6d4', 'D', 30), []);
  const currentPinIcon = useMemo(() => {
    const color = STATUS_COLORS[activeShipment?.status] || '#3b82f6';
    return createPinDivIcon(color, 'L', 34);
  }, [activeShipment?.status]);
  const searchPinIcon = useMemo(() => createPinDivIcon('#a855f7', 'S', 28), []);
  const pickedPinIcon = useMemo(() => createPinDivIcon('#14b8a6', 'P', 28), []);

  const activeColor = STATUS_COLORS[activeShipment?.status] || '#3b82f6';

  return (
    <div className="scai-card mb-6 overflow-hidden">
      {/* Header & Controls Toolbar */}
      <div className="flex flex-col gap-3 border-b border-slate-800/90 bg-[#081122] px-4 py-3.5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-500/15 text-blue-400 border border-blue-500/20">
              <Route className="h-4 w-4" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-white">
                  Shipment Route & Location Map (OpenStreetMap)
                </h2>
                {activeShipment && (
                  <span className="rounded-full border border-slate-700 bg-[#0d1930] px-2 py-0.5 text-[11px] font-medium text-slate-300">
                    {activeShipment.hasLiveGps
                      ? 'Live GPS Telemetry'
                      : 'Last Reported Location (No Live GPS)'}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400">
                Drag, zoom, search hubs via Nominatim, or click markers for route details.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Focused Shipment Picker */}
            {shipments.length > 0 && (
              <select
                aria-label="Select shipment on map"
                value={activeShipment?.id || ''}
                onChange={(e) => {
                  const found = shipments.find((s) => s.id === e.target.value);
                  if (found && onSelectShipment) onSelectShipment(found);
                }}
                className="rounded-lg border border-slate-700/80 bg-[#0c162b] px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500/50"
              >
                {shipments.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.id} — {s.origin} → {s.destination}
                  </option>
                ))}
              </select>
            )}

            {/* Theme Toggle (Dark Dashboard vs Standard OSM) */}
            <div className="flex items-center rounded-lg border border-slate-700/80 bg-[#0c162b] p-0.5 text-xs">
              {[
                { id: 'dark', label: 'Dark OSM' },
                { id: 'standard', label: 'Standard OSM' },
              ].map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setMapTheme(t.id)}
                  className={`rounded-md px-2 py-1 font-medium transition-colors ${
                    mapTheme === t.id
                      ? 'bg-blue-600 text-white'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {/* Zoom & Fit Controls */}
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => handleZoom(1)}
                title="Zoom in"
                className="rounded-lg border border-slate-700/80 bg-[#0c162b] p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
              >
                <ZoomIn className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => handleZoom(-1)}
                title="Zoom out"
                className="rounded-lg border border-slate-700/80 bg-[#0c162b] p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
              >
                <ZoomOut className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={handleFitRoute}
                disabled={!activeShipment}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-[#0c162b] px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-40"
              >
                <LocateFixed className="h-3.5 w-3.5 text-blue-400" />
                Fit Route
              </button>
              <button
                type="button"
                onClick={handleFitAll}
                disabled={shipments.length === 0}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-[#0c162b] px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-40"
              >
                <Maximize2 className="h-3.5 w-3.5 text-cyan-400" />
                Fit All
              </button>
            </div>
          </div>
        </div>

        {/* Location Search, Browser Geolocation, & Map-based Location Selection */}
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <form
            onSubmit={handlePlaceSearch}
            className="relative flex flex-1 max-w-md items-center gap-2"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-2 h-3.5 w-3.5 text-slate-500" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search city, port, or address on map..."
                className="scai-input py-1.5 pl-8 text-xs"
              />
            </div>
            <button
              type="submit"
              disabled={searchingPlace}
              className="scai-btn-secondary py-1.5 px-3 text-xs shrink-0"
            >
              {searchingPlace ? 'Searching...' : 'Find'}
            </button>

            {searchResults.length > 0 && (
              <div className="scai-card absolute left-0 top-full z-[1000] mt-1 w-full max-h-48 overflow-y-auto p-1 shadow-2xl">
                {searchResults.map((item) => (
                  <button
                    key={item.placeId}
                    type="button"
                    onClick={() => handleSelectSearchResult(item)}
                    className="block w-full rounded px-2.5 py-1.5 text-left text-xs text-slate-200 hover:bg-slate-800 truncate"
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            )}
          </form>

          <div className="flex flex-wrap items-center gap-2">
            {/* Karnataka City Route Selector */}
            <select
              aria-label="Preview Origin City"
              value={customOrigin}
              onChange={(e) => setCustomOrigin(e.target.value)}
              className="rounded-lg border border-slate-700/80 bg-[#0c162b] px-2 py-1.5 text-xs text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500/50"
            >
              <option value="">Origin Hub...</option>
              {KARNATAKA_CITIES.map((city) => (
                <option key={city.name} value={city.name}>
                  {city.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Preview Destination City"
              value={customDestination}
              onChange={(e) => setCustomDestination(e.target.value)}
              className="rounded-lg border border-slate-700/80 bg-[#0c162b] px-2 py-1.5 text-xs text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500/50"
            >
              <option value="">Dest Hub...</option>
              {KARNATAKA_CITIES.map((city) => (
                <option key={city.name} value={city.name}>
                  {city.name}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={handleLocateUser}
              disabled={locatingUser}
              className="scai-btn-secondary py-1.5 px-3 text-xs"
            >
              <Crosshair className="h-3.5 w-3.5 text-emerald-400" />
              {locatingUser ? 'Locating...' : 'My Location'}
            </button>
            <button
              type="button"
              onClick={() => setShowDistributors((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                showDistributors
                  ? 'border-purple-400/60 bg-purple-500/20 text-purple-200'
                  : 'border-slate-700/80 bg-[#111f3b] text-slate-300 hover:bg-[#172a50]'
              }`}
            >
              <MapPin className="h-3.5 w-3.5 text-purple-400" />
              Distributors ({distributors.length})
            </button>
            <button
              type="button"
              onClick={() => setPickMode((prev) => !prev)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                pickMode
                  ? 'border-teal-400 bg-teal-500/20 text-teal-200'
                  : 'border-slate-700/80 bg-[#111f3b] text-slate-200 hover:bg-[#172a50]'
              }`}
            >
              <MapPin className="h-3.5 w-3.5 text-teal-400" />
              {pickMode ? 'Click Map to Pick...' : 'Pick Location on Map'}
            </button>
          </div>
        </div>
      </div>

      {/* Tool Feedback / Geolocation Errors / Picked Point Banner */}
      {(toolError || pickedPoint || tileError || customRouteData) && (
        <div className="border-b border-slate-800 bg-[#0a1326] px-4 py-2 text-xs space-y-1">
          {toolError && (
            <div className="flex items-center gap-2 text-rose-300">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>{toolError}</span>
            </div>
          )}
          {tileError && (
            <div className="flex items-center gap-2 text-amber-300">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>{tileError}</span>
            </div>
          )}
          {pickedPoint && (
            <div className="flex flex-wrap items-center justify-between gap-2 text-teal-200">
              <span>
                <strong>Selected Map Point:</strong> {pickedPoint.label} (
                {pickedPoint.lat.toFixed(4)}, {pickedPoint.lng.toFixed(4)})
              </span>
              {onUsePickedLocation && (
                <button
                  type="button"
                  onClick={() => onUsePickedLocation(pickedPoint)}
                  className="rounded bg-teal-600 hover:bg-teal-500 px-2.5 py-1 text-[11px] font-medium text-white"
                >
                  Use in New Shipment
                </button>
              )}
            </div>
          )}
          {customRouteData && (
            <div className="flex flex-wrap items-center justify-between gap-2 text-cyan-200">
              <span>
                <strong>Route Preview:</strong> {customRouteData.origin.name} →{' '}
                {customRouteData.destination.name} ({customRouteData.distanceText}
                {customRouteData.durationText ? ` • ${customRouteData.durationText}` : ''})
              </span>
              <button
                type="button"
                onClick={() => {
                  setCustomOrigin('');
                  setCustomDestination('');
                  setCustomRouteData(null);
                }}
                className="text-slate-400 hover:text-white underline"
              >
                Clear Preview
              </button>
            </div>
          )}
        </div>
      )}

      {/* Interactive OpenStreetMap Canvas */}
      <div
        className={`relative h-[380px] sm:h-[430px] w-full bg-[#060c1a] ${
          mapTheme === 'dark' ? 'scai-osm-dark' : ''
        } ${pickMode ? 'cursor-crosshair' : ''}`}
      >
        <MapContainer
          center={[14.2, 76.1]}
          zoom={7}
          minZoom={2}
          zoomControl={false}
          className="h-full w-full z-0"
        >
          <TileLayer
            url={OSM_TILE_URL}
            attribution={OSM_ATTRIBUTION}
            eventHandlers={{
              tileerror: () =>
                setTileError(
                  'Some OpenStreetMap tiles could not be loaded (check network connectivity).'
                ),
              load: () => setTileError(''),
            }}
          />

          <MapController
            onMapReady={handleMapReady}
            pickMode={pickMode}
            onMapPick={handleMapPick}
          />

          {/* Predefined 8 Karnataka Supply Chain City Markers */}
          {KARNATAKA_CITIES.map((city) => {
            const related = shipments.filter(
              (s) => s.origin === city.name || s.destination === city.name
            );
            const isOriginRole = customOrigin === city.name || activeShipment?.origin === city.name;
            const isDestRole =
              customDestination === city.name || activeShipment?.destination === city.name;
            const cityColor = isOriginRole
              ? '#6366f1'
              : isDestRole
              ? '#06b6d4'
              : '#64748b';

            return (
              <CircleMarker
                key={city.name}
                center={[city.lat, city.lng]}
                radius={6}
                pathOptions={{
                  color: '#e2e8f0',
                  weight: 1.5,
                  fillColor: cityColor,
                  fillOpacity: 0.85,
                }}
              >
                <Popup>
                  <div className="min-w-[180px] space-y-1 text-xs text-slate-200">
                    <p className="text-sm font-semibold text-white">{city.name}</p>
                    <p className="text-[11px] text-slate-400">
                      Karnataka Hub ({city.lat.toFixed(4)}, {city.lng.toFixed(4)})
                    </p>
                    {related.length > 0 ? (
                      <div className="pt-1 border-t border-slate-700 space-y-1">
                        {related.slice(0, 3).map((s) => (
                          <p key={s.id} className="text-[11px]">
                            <strong className="text-blue-300">{s.id}</strong>: {s.origin} →{' '}
                            {s.destination} ({s.status})
                          </p>
                        ))}
                      </div>
                    ) : (
                      <p className="text-[11px] text-slate-400">
                        Available hub for shipment routing
                      </p>
                    )}
                  </div>
                </Popup>
              </CircleMarker>
            );
          })}

          {/* Custom Preview Corridor Route from Origin/Destination Dropdowns */}
          {customRouteData?.positions?.length > 1 && (
            <Polyline
              positions={customRouteData.positions}
              pathOptions={{
                color: '#14b8a6',
                weight: 4,
                opacity: 0.85,
                dashArray: customRouteData.isRoadRoute ? undefined : '6 6',
              }}
            />
          )}

          {/* Overview markers for non-selected shipments */}
          {overviewMarkers.map(({ shipment, coords, label, role }) => (
            <CircleMarker
              key={shipment.id}
              center={[coords.lat, coords.lng]}
              radius={8}
              pathOptions={{
                color: '#ffffff',
                weight: 2,
                fillColor: STATUS_COLORS[shipment.status] || '#64748b',
                fillOpacity: 0.9,
              }}
              eventHandlers={{
                click: () => {
                  if (onSelectShipment) onSelectShipment(shipment);
                },
              }}
            >
              <Popup>
                <ShipmentPopupContent
                  shipment={shipment}
                  markerRole={role}
                  locationText={label}
                  routeMeta={null}
                />
              </Popup>
            </CircleMarker>
          ))}

          {/* Route line for active shipment */}
          {activeRouteData?.routePositions?.length > 1 && (
            <Polyline
              positions={activeRouteData.routePositions}
              pathOptions={{
                color: activeColor,
                weight: 4,
                opacity: 0.9,
                dashArray: activeRouteData.isRoadRoute ? undefined : '8 8',
              }}
            />
          )}

          {/* Active Shipment: Origin Marker */}
          {activeRouteData?.origin?.coords && (
            <Marker
              position={[
                activeRouteData.origin.coords.lat,
                activeRouteData.origin.coords.lng,
              ]}
              icon={originPinIcon}
            >
              <Popup>
                <ShipmentPopupContent
                  shipment={activeRouteData.shipment}
                  markerRole="Origin / Warehouse"
                  locationText={activeRouteData.origin.label}
                  routeMeta={activeRouteData.routeMeta}
                />
              </Popup>
            </Marker>
          )}

          {/* Active Shipment: Destination Marker */}
          {activeRouteData?.destination?.coords && (
            <Marker
              position={[
                activeRouteData.destination.coords.lat,
                activeRouteData.destination.coords.lng,
              ]}
              icon={destPinIcon}
            >
              <Popup>
                <ShipmentPopupContent
                  shipment={activeRouteData.shipment}
                  markerRole="Destination Hub"
                  locationText={activeRouteData.destination.label}
                  routeMeta={activeRouteData.routeMeta}
                />
              </Popup>
            </Marker>
          )}

          {/* Active Shipment: Current / Last Reported Location Marker */}
          {activeRouteData?.current?.coords && (
            <Marker
              position={[
                activeRouteData.current.coords.lat,
                activeRouteData.current.coords.lng,
              ]}
              icon={currentPinIcon}
              zIndexOffset={500}
            >
              <Popup>
                <ShipmentPopupContent
                  shipment={activeRouteData.shipment}
                  markerRole={
                    activeRouteData.shipment.hasLiveGps
                      ? 'Current Location (Live GPS)'
                      : 'Last Reported Location'
                  }
                  locationText={activeRouteData.current.label}
                  routeMeta={activeRouteData.routeMeta}
                />
              </Popup>
            </Marker>
          )}

          {/* Active Partner Distributors */}
          {showDistributors &&
            distributors.map((d) => (
              <CircleMarker
                key={`map-dist-${d.id}`}
                center={[d.latitude, d.longitude]}
                radius={7}
                pathOptions={{
                  color: '#ffffff',
                  weight: 1.5,
                  fillColor: '#a855f7',
                  fillOpacity: 0.9,
                }}
              >
                <Popup>
                  <div className="text-xs text-slate-200 max-w-[220px]">
                    <p className="font-semibold text-purple-300">
                      Partner Distributor · {d.distributor_code}
                    </p>
                    <p className="mt-0.5 font-medium text-white">{d.name}</p>
                    <p className="mt-0.5 text-slate-300">{d.location}</p>
                    <p className="mt-0.5 text-emerald-300">
                      Reliability: {Math.round((d.reliability_score || 0) * 100)}%
                    </p>
                  </div>
                </Popup>
              </CircleMarker>
            ))}

          {/* Searched Place Marker */}
          {searchedPin && (
            <Marker
              position={[searchedPin.lat, searchedPin.lng]}
              icon={searchPinIcon}
            >
              <Popup>
                <div className="text-xs text-slate-200 max-w-[220px]">
                  <p className="font-semibold text-purple-300">Searched Location</p>
                  <p className="mt-1">{searchedPin.label}</p>
                </div>
              </Popup>
            </Marker>
          )}

          {/* User Browser Geolocation Marker */}
          {userPin && (
            <CircleMarker
              center={[userPin.lat, userPin.lng]}
              radius={8}
              pathOptions={{
                color: '#ffffff',
                weight: 2,
                fillColor: '#10b981',
                fillOpacity: 1,
              }}
            >
              <Popup>
                <div className="text-xs text-slate-200">
                  <p className="font-semibold text-emerald-300">Your Current Location</p>
                  <p className="mt-1">{userPin.label}</p>
                </div>
              </Popup>
            </CircleMarker>
          )}

          {/* Picked Location Marker */}
          {pickedPoint && (
            <Marker
              position={[pickedPoint.lat, pickedPoint.lng]}
              icon={pickedPinIcon}
            >
              <Popup>
                <div className="text-xs text-slate-200">
                  <p className="font-semibold text-teal-300">Selected Map Point</p>
                  <p className="mt-1">{pickedPoint.label}</p>
                </div>
              </Popup>
            </Marker>
          )}
        </MapContainer>

        {resolving && (
          <div className="pointer-events-none absolute top-3 left-3 z-[500] inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-[#0b1426]/90 px-3 py-1.5 text-xs text-slate-200 shadow-lg">
            <RefreshCw className="h-3.5 w-3.5 animate-spin text-blue-400" />
            <span>Resolving OpenStreetMap locations & route...</span>
          </div>
        )}
      </div>

      {/* Location / Route Warnings when coordinates or GPS are unavailable */}
      {locationNotices.length > 0 && (
        <div className="border-t border-amber-500/20 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-200 space-y-1">
          {locationNotices.map((msg, idx) => (
            <div key={idx} className="flex items-center gap-2">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
              <span>{msg}</span>
            </div>
          ))}
        </div>
      )}

      {/* Selected Shipment Route Summary & Legend */}
      <div className="flex flex-col gap-3 border-t border-slate-800/90 bg-[#081122] px-4 py-3 text-xs lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-3 text-slate-300">
          <span className="font-semibold text-slate-400 uppercase tracking-wider text-[10px]">
            Markers:
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-indigo-500 text-[9px] font-bold text-white">
              O
            </span>
            Origin
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-cyan-500 text-[9px] font-bold text-white">
              D
            </span>
            Destination
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-blue-500 text-[9px] font-bold text-white">
              L
            </span>
            Last Reported
          </span>
          <span className="text-slate-700">|</span>
          {Object.entries(STATUS_COLORS).map(([status, color]) => (
            <span key={status} className="inline-flex items-center gap-1.5">
              <span
                className="h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: color }}
              />
              {status}
            </span>
          ))}
        </div>

        {activeShipment && (
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-1.5 text-slate-300">
              <MapPin className="h-3.5 w-3.5 text-blue-400" />
              <span>
                <strong>{activeShipment.id}:</strong>{' '}
                {activeShipment.currentLocation
                  ? `${activeShipment.currentLocation} (${
                      activeShipment.hasLiveGps ? 'Live GPS' : 'Last reported'
                    })`
                  : 'Last reported location unavailable'}
              </span>
            </div>
            {activeRouteData?.routeMeta?.note && (
              <span className="inline-flex items-center gap-1 text-slate-400">
                <Navigation className="h-3 w-3 text-cyan-400" />
                {activeRouteData.routeMeta.distanceText
                  ? `${activeRouteData.routeMeta.distanceText}${
                      activeRouteData.routeMeta.durationText
                        ? ` • ${activeRouteData.routeMeta.durationText}`
                        : ''
                    }`
                  : activeRouteData.routeMeta.note}
              </span>
            )}
            <StatusBadge status={activeShipment.status} />
            {onOpenDetails && (
              <button
                type="button"
                onClick={() => onOpenDetails(activeShipment)}
                className="text-blue-400 hover:text-blue-300 font-medium underline"
              >
                Full Details
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
