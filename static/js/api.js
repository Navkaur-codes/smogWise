/**
 * Network calls to the SmogWise API. Every failure becomes an Error with a user-friendly message.
 */

export const SERVER_HINT =
  "Open SmogWise from its server address (for example http://localhost:8000), not the HTML file directly.";
export const NETWORK_ERROR = `Could not reach the SmogWise server. ${SERVER_HINT}`;
export const TIMEOUT_MS = 60_000;

function isJson(response) {
  return (response.headers.get("content-type") || "").includes("application/json");
}

/** Fetch JSON, or throw an Error carrying the server's friendly `detail` message. */
export async function requestJson(url, options = {}) {
  let response;
  try {
    response = await fetch(url, { ...options, signal: AbortSignal.timeout(TIMEOUT_MS) });
  } catch {
    throw new Error(NETWORK_ERROR);
  }
  if (!isJson(response)) {
    throw new Error(`Unexpected response from the server (HTTP ${response.status}). ${SERVER_HINT}`);
  }
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (HTTP ${response.status}).`);
  }
  return data;
}

/** Limits and option lists from GET /api/config. */
export const fetchConfig = () => requestJson("/api/config");

/** City matches for a search query. */
export const searchPlaces = (query) => requestJson(`/api/geocode?q=${encodeURIComponent(query)}`);

/** Build a plan for a request body. */
export const createPlan = (body) =>
  requestJson("/api/plan", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });

export const WEATHER_URL = "https://api.open-meteo.com/v1/forecast";
export const WEATHER_TIMEOUT_MS = 8_000;
const WEATHER_COLUMNS = ["wind_speed_10m", "boundary_layer_height", "temperature_2m"];

/** Query string for the same weather window the server would request (23 past + 48 forecast hours). */
export function weatherUrl(location) {
  const params = new URLSearchParams({
    latitude: location.latitude.toFixed(2),
    longitude: location.longitude.toFixed(2),
    hourly: WEATHER_COLUMNS.join(","),
    timezone: "auto",
    past_hours: "23",
    forecast_hours: "48",
  });
  return `${WEATHER_URL}?${params}`;
}

/** Keep only the expected columns, and only if every column has one value per hour. */
export function pickWeather(hourly) {
  if (!hourly || !Array.isArray(hourly.time)) return null;
  const picked = { time: hourly.time };
  for (const column of WEATHER_COLUMNS) {
    if (!Array.isArray(hourly[column]) || hourly[column].length !== hourly.time.length) return null;
    picked[column] = hourly[column];
  }
  return picked;
}

/**
 * Hourly wind and mixing height fetched by the visitor's own browser (its own Open-Meteo quota).
 * Optional: any failure returns null and the server falls back to its own data.
 */
export async function fetchWeather(location) {
  try {
    const response = await fetch(weatherUrl(location), { signal: AbortSignal.timeout(WEATHER_TIMEOUT_MS) });
    if (!response.ok) return null;
    return pickWeather((await response.json()).hourly);
  } catch {
    return null;
  }
}

/** The pre-built Delhi example plan (no AI or air-data calls). */
export const fetchSamplePlan = () => requestJson("/api/plan/sample");
