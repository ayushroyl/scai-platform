// OpenStreetMap Nominatim & OSRM routing service (zero API key required).
// Includes request throttling/caching to comply with public OSM usage policies.

const GEOCODE_CACHE_PREFIX = 'scai_osm_geo_v1:';
const memoryGeocodeCache = new Map();
const inFlightGeocode = new Map();

// Predefined Karnataka Shipment Cities (accurate geographical coordinates, zero API lookup needed)
export const KARNATAKA_CITIES = [
  { name: 'Bengaluru', lat: 12.9716, lng: 77.5946, label: 'Bengaluru, Karnataka' },
  { name: 'Mangaluru', lat: 12.9141, lng: 74.856, label: 'Mangaluru, Karnataka' },
  { name: 'Mysuru', lat: 12.2958, lng: 76.6394, label: 'Mysuru, Karnataka' },
  { name: 'Hubballi', lat: 15.3647, lng: 75.124, label: 'Hubballi, Karnataka' },
  { name: 'Chitradurga', lat: 14.2251, lng: 76.398, label: 'Chitradurga, Karnataka' },
  { name: 'Raichur', lat: 16.212, lng: 77.3439, label: 'Raichur, Karnataka' },
  { name: 'Shivamogga', lat: 13.9299, lng: 75.5681, label: 'Shivamogga, Karnataka' },
  { name: 'Kundapura', lat: 13.6316, lng: 74.69, label: 'Kundapura, Karnataka' },
  { name: 'Challakere', lat: 14.3122, lng: 76.6512, label: 'Challakere, Karnataka' },
];

/** Default operator dispatch hub (warehouse departure). */
export const OPERATOR_ORIGIN_HUB = KARNATAKA_CITIES[0];

/** Common customer delivery default for Karnataka coastal demos. */
export const DEFAULT_CUSTOMER_DESTINATION = KARNATAKA_CITIES[1];

// Known major logistics hubs pre-seeded only for instant zero-request display
// on exact city labels, while any new/custom address queries Nominatim live.
const KNOWN_HUB_COORDS = {
  ...Object.fromEntries(
    KARNATAKA_CITIES.map((c) => [
      c.name.toLowerCase(),
      { lat: c.lat, lng: c.lng, label: c.label },
    ])
  ),
  ...Object.fromEntries(
    KARNATAKA_CITIES.map((c) => [
      c.label.toLowerCase(),
      { lat: c.lat, lng: c.lng, label: c.label },
    ])
  ),
  mangalore: { lat: 12.9141, lng: 74.856, label: 'Mangaluru, Karnataka' },
  'mangalore, karnataka': { lat: 12.9141, lng: 74.856, label: 'Mangaluru, Karnataka' },
  'shenzhen, cn': { lat: 22.5431, lng: 114.0579, label: 'Shenzhen, Guangdong, China' },
  'los angeles, us': { lat: 34.0522, lng: -118.2437, label: 'Los Angeles, CA, USA' },
  'honolulu, hi, us': { lat: 21.3069, lng: -157.8583, label: 'Honolulu, HI, USA' },
  'rotterdam, nl': { lat: 51.9244, lng: 4.4777, label: 'Rotterdam, Netherlands' },
  'chicago, us': { lat: 41.8781, lng: -87.6298, label: 'Chicago, IL, USA' },
  'halifax, ns, ca': { lat: 44.6488, lng: -63.5752, label: 'Halifax, NS, Canada' },
  'chennai, in': { lat: 13.0827, lng: 80.2707, label: 'Chennai, Tamil Nadu, India' },
  'frankfurt, de': { lat: 50.1109, lng: 8.6821, label: 'Frankfurt am Main, Germany' },
  'busan, kr': { lat: 35.1796, lng: 129.0756, label: 'Busan, South Korea' },
  'seattle, us': { lat: 47.6062, lng: -122.3321, label: 'Seattle, WA, USA' },
  'anchorage, ak, us': { lat: 61.2181, lng: -149.9003, label: 'Anchorage, AK, USA' },
  'monterrey, mx': { lat: 25.6866, lng: -100.3161, label: 'Monterrey, Nuevo León, Mexico' },
  'dallas, us': { lat: 32.7767, lng: -96.797, label: 'Dallas, TX, USA' },
  'laredo, tx, us': { lat: 27.5306, lng: -99.4803, label: 'Laredo, TX, USA' },
  'singapore, sg': { lat: 1.3521, lng: 103.8198, label: 'Singapore' },
  'tokyo, jp': { lat: 35.6762, lng: 139.6503, label: 'Tokyo, Japan' },
  'hamburg, de': { lat: 53.5511, lng: 9.9937, label: 'Hamburg, Germany' },
  'newark, us': { lat: 40.7357, lng: -74.1724, label: 'Newark, NJ, USA' },
  'newark, nj, us': { lat: 40.7357, lng: -74.1724, label: 'Newark, NJ, USA' },
};

let lastNominatimCallMs = 0;
let nominatimQueue = Promise.resolve();

function scheduleNominatim(fn) {
  const next = nominatimQueue.then(async () => {
    const elapsed = Date.now() - lastNominatimCallMs;
    if (elapsed < 1050) {
      await new Promise((r) => setTimeout(r, 1050 - elapsed));
    }
    lastNominatimCallMs = Date.now();
    return fn();
  });
  nominatimQueue = next.catch(() => {});
  return next;
}

function readLocalGeocodeCache(cacheKey) {
  if (memoryGeocodeCache.has(cacheKey)) {
    return memoryGeocodeCache.get(cacheKey);
  }
  try {
    const raw = localStorage.getItem(GEOCODE_CACHE_PREFIX + cacheKey);
    if (raw) {
      const parsed = JSON.parse(raw);
      memoryGeocodeCache.set(cacheKey, parsed);
      return parsed;
    }
  } catch {
    // ignore storage read issues
  }
  return null;
}

function writeLocalGeocodeCache(cacheKey, value) {
  memoryGeocodeCache.set(cacheKey, value);
  try {
    localStorage.setItem(GEOCODE_CACHE_PREFIX + cacheKey, JSON.stringify(value));
  } catch {
    // ignore storage quota errors
  }
}

export function haversineDistanceKm(a, b) {
  if (!a || !b) return 0;
  const toRad = (deg) => (deg * Math.PI) / 180;
  const R = 6371;
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const sinLat = Math.sin(dLat / 2);
  const sinLng = Math.sin(dLng / 2);
  const h =
    sinLat * sinLat +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * sinLng * sinLng;
  return 2 * R * Math.asin(Math.sqrt(h));
}

export function formatDistance(km) {
  if (!Number.isFinite(km) || km <= 0) return '';
  return km >= 1000
    ? `${Math.round(km).toLocaleString()} km`
    : `${km.toFixed(1)} km`;
}

export function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return '';
  const totalMin = Math.round(seconds / 60);
  const hrs = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  if (hrs === 0) return `${mins} min`;
  return mins > 0 ? `${hrs} hr ${mins} min` : `${hrs} hr`;
}

/**
 * Resolves numeric lat/lng if supplied, otherwise checks local hub/cache,
 * then queries OpenStreetMap Nominatim (respecting rate limit).
 * Never invents fake coordinates when data is missing or unresolvable.
 */
export async function resolveLocationCoords(explicitCoords, placeLabel) {
  if (
    explicitCoords &&
    typeof explicitCoords.lat === 'number' &&
    typeof explicitCoords.lng === 'number' &&
    Number.isFinite(explicitCoords.lat) &&
    Number.isFinite(explicitCoords.lng)
  ) {
    return {
      coords: explicitCoords,
      source: 'coordinates',
      label:
        placeLabel ||
        `${explicitCoords.lat.toFixed(4)}, ${explicitCoords.lng.toFixed(4)}`,
    };
  }

  const trimmed = (placeLabel || '').trim();
  if (!trimmed) {
    return {
      coords: null,
      unavailable: true,
      reason: 'Location string and coordinates are missing.',
    };
  }

  const cacheKey = trimmed.toLowerCase();
  if (KNOWN_HUB_COORDS[cacheKey]) {
    const hub = KNOWN_HUB_COORDS[cacheKey];
    return {
      coords: { lat: hub.lat, lng: hub.lng },
      source: 'hub-directory',
      label: hub.label,
    };
  }

  const cached = readLocalGeocodeCache(cacheKey);
  if (cached) return cached;

  if (inFlightGeocode.has(cacheKey)) {
    return inFlightGeocode.get(cacheKey);
  }

  const promise = scheduleNominatim(async () => {
    try {
      const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&q=${encodeURIComponent(
        trimmed
      )}`;
      const res = await fetch(url, {
        headers: {
          Accept: 'application/json',
        },
      });
      if (!res.ok) {
        return {
          coords: null,
          unavailable: true,
          reason: `Nominatim geocoding returned HTTP ${res.status}.`,
        };
      }
      const items = await res.json();
      const first = items?.[0];
      const lat = Number(first?.lat);
      const lng = Number(first?.lon);
      if (!first || !Number.isFinite(lat) || !Number.isFinite(lng)) {
        const miss = {
          coords: null,
          unavailable: true,
          reason: `No OpenStreetMap location found for "${trimmed}".`,
        };
        writeLocalGeocodeCache(cacheKey, miss);
        return miss;
      }

      const resolved = {
        coords: { lat, lng },
        source: 'nominatim',
        label: first.display_name || trimmed,
      };
      writeLocalGeocodeCache(cacheKey, resolved);
      return resolved;
    } catch (err) {
      return {
        coords: null,
        unavailable: true,
        reason: err?.message || `Unable to geocode "${trimmed}" via Nominatim.`,
      };
    } finally {
      inFlightGeocode.delete(cacheKey);
    }
  });

  inFlightGeocode.set(cacheKey, promise);
  return promise;
}

/**
 * Search places via OpenStreetMap Nominatim for interactive map location search.
 */
export async function searchLocations(query) {
  const trimmed = (query || '').trim();
  if (!trimmed) return [];

  const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&q=${encodeURIComponent(
    trimmed
  )}`;
  const res = await fetch(url, {
    headers: { Accept: 'application/json' },
  });
  if (!res.ok) {
    throw new Error(`Location search failed (HTTP ${res.status}).`);
  }
  const results = await res.json();
  return (results || [])
    .map((item) => ({
      placeId: item.place_id,
      label: item.display_name,
      lat: Number(item.lat),
      lng: Number(item.lon),
    }))
    .filter((item) => Number.isFinite(item.lat) && Number.isFinite(item.lng));
}

/**
 * Reverse geocode coordinates when a user picks a point on the map or uses GPS.
 */
export async function reverseGeocodeCoords(lat, lng) {
  try {
    const url = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${encodeURIComponent(
      lat
    )}&lon=${encodeURIComponent(lng)}`;
    const res = await fetch(url, { headers: { Accept: 'application/json' } });
    if (!res.ok) return `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
    const data = await res.json();
    const addr = data?.address || {};
    const city =
      addr.city || addr.town || addr.village || addr.state || addr.county;
    const country = addr.country_code ? addr.country_code.toUpperCase() : '';
    if (city && country) return `${city}, ${country}`;
    return data?.display_name || `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
  } catch {
    return `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
  }
}

/**
 * Computes road route via OSRM public router; falls back transparently to
 * great-circle corridor distance when sea/air crossing has no road path.
 */
export async function fetchOsrmRoute(origin, destination) {
  if (!origin || !destination) {
    return { status: 'UNAVAILABLE', message: 'Missing origin or destination.' };
  }

  const straightKm = haversineDistanceKm(origin, destination);

  try {
    const url = `https://router.project-osrm.org/route/v1/driving/${origin.lng},${origin.lat};${destination.lng},${destination.lat}?overview=full&geometries=geojson`;
    const res = await fetch(url, { headers: { Accept: 'application/json' } });
    if (res.ok) {
      const data = await res.json();
      const route = data?.routes?.[0];
      if (data?.code === 'Ok' && route?.geometry?.coordinates?.length > 1) {
        const path = route.geometry.coordinates.map(([lng, lat]) => [lat, lng]);
        return {
          status: 'OK',
          path,
          distanceText: formatDistance(route.distance / 1000),
          durationText: formatDuration(route.duration),
        };
      }
    }
  } catch {
    // Fall through to great-circle corridor if OSRM cannot route across oceans
  }

  return {
    status: 'NO_ROAD_ROUTE',
    distanceText: formatDistance(straightKm),
    durationText: '',
    message:
      'Overseas/air leg (no continuous road route) — displaying direct corridor distance.',
  };
}
