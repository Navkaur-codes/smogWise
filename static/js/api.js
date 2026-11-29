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

/** The pre-built Delhi example plan (no AI or air-data calls). */
export const fetchSamplePlan = () => requestJson("/api/plan/sample");
